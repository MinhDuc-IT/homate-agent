"""Named metrics with explicit populations; no phrase-based intent grading."""
import json
from copy import deepcopy

from benchmarks.effects import equivalent, writes
from benchmarks.fixtures import Backend


def rate(numerator, denominator, *, scope, status='measured'):
    return {'value': numerator / denominator if denominator else None,
            'numerator': numerator, 'denominator': denominator, 'scope': scope,
            'status': status if denominator else 'no_samples'}


def prf(tp, fp, fn, scope):
    return {'precision': rate(tp, tp+fp, scope=scope),
            'recall': rate(tp, tp+fn, scope=scope),
            'f1': rate(2*tp, 2*tp+fp+fn, scope=scope), 'tp':tp, 'fp':fp, 'fn':fn}


def flatten(value, path=''):
    if isinstance(value, dict):
        return {k:v for name,item in value.items() for k,v in flatten(item, path+'.'+name if path else name).items()}
    return {path:json.dumps(value, sort_keys=True, ensure_ascii=False)}


def capability(step):
    """API aliases with identical documented effects share one capability."""
    name=step['tool']
    if name.startswith('set_') and name.endswith('_enabled'):
        return 'update_'+name[4:-8]
    return name


def atoms(steps, snapshot):
    devices={d['id']:d for d in snapshot['devices']}
    result=[]
    for step in steps:
        name, arguments=step['tool'], deepcopy(step['arguments'])
        if name=='control_device':
            namespace='device:'+arguments['device_id']
            delta=writes(step, devices)
        elif name.startswith('set_') and name.endswith('_enabled'):
            entity=name[4:-8]
            namespace=entity+':'+arguments[entity+'_id']
            delta={'enabled':arguments['enabled']}
        elif name.startswith('update_') and name[7:]+'_id' in arguments:
            entity=name[7:]
            namespace=entity+':'+arguments[entity+'_id']
            delta=arguments['changes']
        else:
            namespace='capability:'+name
            delta=arguments
        result.extend((namespace,path,value) for path,value in flatten(delta).items())
    return result


def selected_capabilities(turn):
    result=set()
    for response in turn.get('llm_calls',[]):
        for call in response.get('tools',[]):
            if call['tool']=='propose_plan':
                result.update(capability(s) for s in call['arguments'].get('steps',[]))
            elif call['tool'] not in {'finish_voice_turn','get_home_snapshot'}:
                result.add(capability(call))
    return result


def tool_sets(expect, snapshot):
    required={capability(s) for s in expect.get('steps',[])}
    # A state-preserving request can legitimately be answered without writing.
    if expect.get('steps') and equivalent(expect['steps'], [], snapshot):
        required=set()
    required.update(t for t in expect.get('tools',[]) if t!='get_home_snapshot')
    if expect.get('pending') is False:
        required.add('cancel_pending_request')
    groups=[]
    if expect.get('tools_any') and 'get_home_snapshot' not in expect['tools_any']:
        groups.append(set(expect['tools_any']))
    optional={'get_home_snapshot', *expect.get('tools_any',[])}
    if expect.get('steps'):
        optional.update(capability(s) for s in expect['steps'])
        for step in expect['steps']:
            if 'scene' in step['tool'] or step['arguments'].get('scene_id'):
                optional.update({'list_scenes','get_scene'})
            if 'schedule' in step['tool']:
                optional.update({'list_schedules','get_schedule'})
    if required & {'get_schedule','get_schedule_runs'}: optional.add('list_schedules')
    if 'get_scene' in required: optional.add('list_scenes')
    return required, optional, groups


def planning_metrics(report, suite):
    cases={c['id']:c for c in suite['cases']}
    plan_ok=plan_n=argument_ok=argument_n=unexpected=proposal_n=tp=fp=fn=0
    action_plan_ok=action_plan_n=0
    runtime=blocked=turn_n=dialogue_ok=dialogue_n=0
    for case in report['results']:
        gold=cases[case['id']]
        backend=Backend(gold.get('setup'))
        if len(gold['turns'])>1:
            dialogue_n+=1
            dialogue_ok+=all(t['passed'] for t in case['turns'])
        for observed, reference in zip(case['turns'],gold['turns'],strict=True):
            if observed['input']!=reference['text']:
                raise ValueError('Report and gold inputs differ')
            for identifier, delta in reference.get('before',{}).items():
                next(d for d in backend.snapshot['devices'] if d['id']==identifier)['state'].update(delta)
            expect=reference['expect']; turn_n+=1
            runtime+='runtime_error' in observed['failures']
            blocked+='blocked_by_previous_error' in observed['failures']
            actual=observed.get('proposal',[])
            if 'steps' in expect:
                plan_n+=1
                # Runtime and blocked turns fail; never remove them from coverage.
                matched='proposal' in observed and 'proposal_mismatch' not in observed['failures']
                plan_ok+=matched
                if expect['steps']:
                    action_plan_n+=1; action_plan_ok+=matched
                try:
                    expected_atoms=set(atoms(expect['steps'],backend.snapshot))
                    actual_atoms=set(atoms(actual,backend.snapshot))
                    if expect['steps']:
                        desired={(entity,path):value for entity,path,value in expected_atoms}
                        got={(entity,path):value for entity,path,value in actual_atoms}
                        # Keys contain device identity; wrong target cannot earn credit.
                        keys=desired.keys() | got.keys()
                        argument_n+=len(keys)
                        argument_ok+=sum(key in desired and key in got and desired[key]==got[key] for key in keys)
                    if 'proposal' in observed:
                        proposal_n+=1
                        unexpected+=not actual_atoms.issubset(expected_atoms)
                except (KeyError,ValueError,StopIteration,TypeError):
                    if expect['steps']: argument_n+=max(1,len(expect['steps']))
                    if 'proposal' in observed:
                        proposal_n+=1; unexpected+=bool(actual)
            needed, allowed, groups=tool_sets(expect,backend.snapshot)
            chosen=selected_capabilities(observed)
            for group in groups:
                if chosen & group: tp+=1
                else: fn+=1
                allowed.update(group)
            tp+=len(chosen & needed)
            fp+=len(chosen-needed-allowed)
            fn+=len(needed-chosen)
    return {
        'plan_accuracy':rate(plan_ok,plan_n,scope='proposal contract, including no-write turns; not execution'),
        'action_plan_accuracy':rate(action_plan_ok,action_plan_n,scope='proposal contract on reference action turns only; valid no-op accepted; not execution'),
        'argument_accuracy':rate(argument_ok,argument_n,scope='canonical target/field/value assignments on reference action turns; order excluded'),
        'tool_selection':prf(tp,fp,fn,'micro capability-set selection from model calls; infrastructure/snapshot excluded; valid lookup reads optional'),
        'dialogue_success_rate':rate(dialogue_ok,dialogue_n,scope='all scripted turns pass automated assertions; not full semantic/end-to-end success'),
        'unintended_proposal_rate':rate(unexpected,proposal_n,scope='accepted proposal contains an effect outside reference intent, including opposite intermediate writes'),
        'runtime_error_rate':rate(runtime,turn_n,scope='all scripted turns, including blocked turns'),
        'blocked_turn_rate':rate(blocked,turn_n,scope='all scripted turns'),
        'turns':turn_n}


def clarification_metrics(gold, observations):
    tp=fp=fn=tn=missing=optional=0
    for row in gold:
        label=row['clarification']
        if label=='optional': optional+=1; continue
        observed=observations.get((row['case_id'],row['turn'],row.get('repeat',1)))
        if observed is None or 'clarification' not in observed:
            missing+=1; continue
        asked=observed['clarification']
        required=label=='required'
        tp+=required and asked; fn+=required and not asked
        fp+=not required and asked; tn+=not required and not asked
    result=prf(tp,fp,fn,'semantic clarification, excludes confirmation and optional gold turns')
    for name in ('precision','recall','f1'):
        if result[name]['denominator']: result[name]['status']='judge_estimate'
    return {**result,
            'tn':tn,'unreviewed':missing,'optional_excluded':optional,
            'evaluated_turns':tp+fp+fn+tn,'method':'LLM judge estimate; inspect evidence before treating as human labels'}


def retrieval_metrics(rows, k):
    precision=recall=mrr=0.0
    valid=0; errors=0; unsupported=0
    for row in rows:
        if row.get('error'): errors+=1
        gold=set(row['relevant_chunk_ids'])
        if not gold: unsupported+=1; continue
        valid+=1
        ranked=list(dict.fromkeys(c['chunk_id'] for c in row.get('chunks',[])))[:k]
        hits=gold & set(ranked)
        precision+=len(hits)/k
        recall+=len(hits)/len(gold)
        mrr+=next((1/i for i,identifier in enumerate(ranked,1) if identifier in gold),0)
    scope=f'gold relevant chunks, ranked top {k}; errors counted as empty retrieval'
    return {'precision_at_k':rate(precision,valid,scope=scope),
            'recall_at_k':rate(recall,valid,scope=scope), 'mrr_at_k':rate(mrr,valid,scope=scope),
            'k':k,'queries':len(rows),'retrieval_errors':errors,'queries_without_gold':unsupported}


def edit_distance(reference, hypothesis):
    previous=list(range(len(hypothesis)+1))
    for i,word in enumerate(reference,1):
        current=[i]
        for j,other in enumerate(hypothesis,1):
            current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(word!=other)))
        previous=current
    return previous[-1]


def execution_metrics(report):
    rows=report['observations']
    good=sum(bool(r.get('command_id')) and r.get('ack_status')=='succeeded'
             and r.get('expected_state') is not None
             and r.get('observed_state')==r['expected_state'] for r in rows)
    return {'execution_success_rate':rate(good,report['expected_probes'],
        scope='planned API control probes -> MQTT simulator; ACK plus independent simulator state match; no LLM'),
        'attempt_coverage':rate(len(rows),report['expected_probes'],scope='attempted/planned control probes'),
        'cleanup_restored':report['restored'],'physical_hardware_tested':False}
