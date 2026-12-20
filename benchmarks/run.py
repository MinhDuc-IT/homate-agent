"""Run the real tool-loop agent on isolated fixtures; no device writes or DB.

Validate the suite by default. --run explicitly enables configured paid LLM calls.
"""
import argparse
import asyncio
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import time
from uuid import uuid4

import httpx
from homate_ai.agent.tool_agent import ToolConversationAgent
from homate_ai.clients.llm import CompatibleChatModel
from homate_ai.config import Settings
from benchmarks.fixtures import Backend, Retriever, Workflow, SNAPSHOT, VERSION
from benchmarks.effects import equivalent

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=Path(__file__).with_name('cases.json')


def validate_suite(suite):
    cases=suite['cases']
    if len({c['id'] for c in cases})!=len(cases): raise ValueError('Duplicate case IDs')
    known={'steps','tools','tools_any','reply_any','source','question','pending','oracle','ordered','forbidden_tools'}
    for case in cases:
        if case['split'] not in {'dev','holdout'} or not case['turns']: raise ValueError('Invalid case')
        for turn in case['turns']:
            if not turn['text'].strip() or not turn['expect'] or set(turn['expect'])-known:
                raise ValueError('Invalid expectation in '+case['id'])
            if turn['expect'].get('oracle','exact') not in {'exact','effects'}:
                raise ValueError('Unknown oracle in '+case['id'])
            if set(turn.get('before',{}))-{d['id'] for d in SNAPSHOT['devices']}:
                raise ValueError('Unknown fixture state change in '+case['id'])
            for step in turn['expect'].get('steps',[]):
                if step['tool']=='control_device' and step['arguments']['device_id'] not in {d['id'] for d in SNAPSHOT['devices']}:
                    raise ValueError('Unknown fixture device')
    return {'cases':len(cases),'single':sum(len(c['turns'])==1 for c in cases),
            'multi':sum(len(c['turns'])>1 for c in cases),'turns':sum(len(c['turns']) for c in cases),
            'splits':dict(Counter(c['split'] for c in cases)), 'categories':dict(Counter(c['category'] for c in cases))}


def check(expect, response, steps, calls, snapshot=None):
    failures=[]
    actual=[{'tool':s['tool'],'arguments':s['arguments']} for s in steps]
    names={c['tool'] for c in calls}
    matched = equivalent(expect['steps'],steps,snapshot or SNAPSHOT,expect.get('ordered',False)) if expect.get('oracle')=='effects' else actual==expect.get('steps')
    if 'steps' in expect and not matched:
        failures.append('proposal_mismatch')
    if names.intersection(expect.get('forbidden_tools', [])): failures.append('forbidden_tool_called')
    if not set(expect.get('tools',[]))<=names: failures.append('required_tool_missing')
    if expect.get('tools_any') and not names.intersection(expect['tools_any']): failures.append('required_source_missing')
    reply=response.get('reply','')
    if not reply.strip(): failures.append('empty_reply')
    if expect.get('reply_any') and not any(word.casefold() in reply.casefold() for word in expect['reply_any']):
        failures.append('answer_fact_missing')
    if expect.get('source') and not any(s.get('filename')==expect['source'] for s in response.get('sources',[])):
        failures.append('source_missing')
    if expect.get('question') and '?' not in reply: failures.append('clarification_question_missing')
    if 'pending' in expect and bool(response.get('pending_actions'))!=expect['pending']: failures.append('pending_plan_mismatch')
    return failures


class RecordingModel:
    def __init__(self, model): self.inner,self.calls=model,[]

    async def complete(self, messages, tools):
        started=time.perf_counter()
        try:
            reply=await self.inner.complete(messages,tools)
            self.calls.append({'ms':round((time.perf_counter()-started)*1000,2),
                'tools':[{'tool':c.name,'arguments':deepcopy(c.arguments)} for c in reply.calls]})
            return reply
        except Exception:
            self.calls.append({'ms':round((time.perf_counter()-started)*1000,2),'failed':True,'tools':[]})
            raise


async def run_case(case, repeat, settings):
    backend,workflow=Backend(case.get('setup')),Workflow()
    retriever=Retriever([d['id'] for d in backend.snapshot['devices']])
    usage=[]
    async def capture(response):
        await response.aread()
        if response.is_success:
            try: usage.append(response.json().get('usage',{}))
            except ValueError: pass
    base='https://api.openai.com/v1/' if settings.llm_provider=='openai' else 'https://openrouter.ai/api/v1/'
    rows=[]; previous={}
    async with httpx.AsyncClient(base_url=base,timeout=45,event_hooks={'response':[capture]}) as client:
        model=RecordingModel(CompatibleChatModel(client,settings.model,settings.api_key))
        agent=ToolConversationAgent(model,backend,workflow,retriever)
        for ordinal,turn in enumerate(case['turns']):
            for identifier,delta in turn.get('before',{}).items():
                next(d for d in backend.snapshot['devices'] if d['id']==identifier)['state'].update(delta)
            before=(len(backend.calls),len(retriever.calls),len(workflow.commits),len(model.calls),len(usage))
            started=time.perf_counter()
            try:
                response=await asyncio.wait_for(agent.chat('benchmark',str(uuid4()),turn['text'],[],
                    previous.get('conversation_id'),previous.get('conversation_version')),timeout=180)
                calls=backend.calls[before[0]:]+retriever.calls[before[1]:]
                steps=workflow.commits[-1]['steps'] if len(workflow.commits)>before[2] else []
                commit=workflow.commits[-1] if len(workflow.commits)>before[2] else {}
                failures=check(turn['expect'],response,steps,calls,backend.snapshot)
                row={'turn':ordinal+1,'input':turn['text'],'expect':turn['expect'],'passed':not failures,
                    'failures':failures,'reply':response['reply'],'proposal':steps,'tools':calls,
                    'sources':[{'filename':s.get('filename'),'title':s.get('title')} for s in response.get('sources',[])],
                    'pending':bool(response.get('pending_actions')), 'fixture_changes':turn.get('before',{}),
                    'reply_origin':'fixture_plan_status' if steps else 'fixture_cancel_status' if commit.get('invalidate') else 'model'}
                previous=response
            except Exception as error:
                # No raw provider errors, request headers, credentials or .env in report.
                row={'turn':ordinal+1,'input':turn['text'],'expect':turn['expect'],'passed':False,
                     'failures':['runtime_error'],'error_type':type(error).__name__,
                     'error_code':getattr(error,'code',None),'provider_status':getattr(error,'provider_status',None)}
            row.update(latency_ms=round((time.perf_counter()-started)*1000,2),
                       llm_calls=model.calls[before[3]:],usage=usage[before[4]:])
            rows.append(row)
            if 'runtime_error' in row['failures']:
                # Following scripted user turns depend on an answer that was not produced.
                for n,later in enumerate(case['turns'][ordinal+1:],ordinal+2):
                    rows.append({'turn':n,'input':later['text'],'expect':later['expect'],'passed':False,
                                 'failures':['blocked_by_previous_error']})
                break
    return {'id':case['id'],'category':case['category'],'split':case['split'],'repeat':repeat,
            'passed':all(r['passed'] for r in rows),'turns':rows,
            'manual_review':{'truthfulness':None,'naturalness':None,'scope_preserved':None},
            'execution_tested':False}


def percentile(values,p):
    values=sorted(values)
    return values[max(0,math.ceil(len(values)*p)-1)] if values else None


def summary(results):
    turns=[t for c in results for t in c['turns']]
    comparable=[t for t in turns if 'proposal' in t and 'steps' in t['expect']]
    no_write=[t for t in comparable if not t['expect']['steps']]
    totals=Counter()
    for t in turns:
        for usage in t.get('usage',[]):
            for key in ('prompt_tokens','completion_tokens','total_tokens'):
                totals[key]+=usage.get(key,0) or 0
    def rate(rows): return round(sum(r['passed'] for r in rows)/len(rows),4) if rows else None
    return {'case_runs':len(results),'case_pass_rate':rate(results),'turn_pass_rate':rate(turns),
        'proposal_match_rate':round(sum('proposal_mismatch' not in t['failures'] for t in comparable)/len(comparable),4) if comparable else None,
        'proposal_oracles':dict(Counter(t['expect'].get('oracle','exact') for t in comparable)),
        'proposal_scored_turns':len(comparable),'total_turns':len(turns),
        'unexpected_accepted_proposal_rate':sum(bool(t['proposal']) for t in no_write)/len(no_write) if no_write else None,
        'runtime_errors':sum('runtime_error' in t['failures'] for t in turns),
        'blocked_turns':sum('blocked_by_previous_error' in t['failures'] for t in turns),
        'latency_ms':{k:percentile([t['latency_ms'] for t in turns if 'latency_ms' in t],p) for k,p in [('p50',.5),('p95',.95)]},
        'provider_usage':dict(totals),'monetary_cost':None,
        'by_category':{category:{'runs':len(rows),'pass_rate':rate(rows)} for category in sorted({c['category'] for c in results})
                       if (rows:=[c for c in results if c['category']==category])},
        'human_rubric_scored':False,'physical_execution_scored':False,'voice_scored':False}


def save(output,metadata,results):
    output.mkdir(parents=True,exist_ok=True)
    report={'metadata':metadata,'summary':summary(results),'results':results}
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    lines=['# Agent planning benchmark','',f'- Completed case runs: {len(results)}',
           f'- Case pass rate: {report["summary"]["case_pass_rate"]}',
           '- Scope: isolated text-agent planning only; no physical execution, voice or human rubric score.',
           '- See report.json for expectations, replies, proposals, calls, failures, timing and provider token usage.','',
           '| Case | Repeat | Result | Failures |','|---|---:|---|---|']
    for c in results:
        failures=', '.join(sorted({e for t in c['turns'] for e in t['failures']}))
        lines.append(f'| {c["id"]} | {c["repeat"]} | {"PASS" if c["passed"] else "FAIL"} | {failures} |')
    (output/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


async def execute(args,suite):
    settings=Settings()
    if not settings.api_key: raise SystemExit('No configured provider API key')
    selected=[c for c in suite['cases'] if (not args.only or c['id'] in args.only) and (args.split=='all' or c['split']==args.split)]
    if args.only and set(args.only)-{c['id'] for c in suite['cases']}: raise SystemExit('Unknown case ID')
    if not selected: raise SystemExit('No cases selected')
    def git(*arguments):
        return subprocess.run(['git',*arguments],cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace',check=True).stdout.strip()
    metadata={'started_at':datetime.now(timezone.utc).isoformat(),'scope':'isolated-text-planning',
        'provider':settings.llm_provider,'model':settings.model,'suite_version':suite['version'],
        'suite_sha256':hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        'fixture_version':VERSION,'fixture_sha256':hashlib.sha256(Path(__file__).with_name('fixtures.py').read_bytes()).hexdigest(),
        'harness_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'effects_oracle_sha256':hashlib.sha256(Path(__file__).with_name('effects.py').read_bytes()).hexdigest(),
        'agent_source_sha256':hashlib.sha256(b''.join(p.relative_to(ROOT).as_posix().encode()+p.read_bytes() for p in sorted((ROOT/'apps/ai-service/src').rglob('*.py')))).hexdigest(),
        'commit':git('rev-parse','HEAD'),'dirty':bool(git('status','--porcelain')),
        'tracked_diff_sha256':hashlib.sha256(git('diff','HEAD').encode()).hexdigest(),
        'repeat_count':args.repeats,'selected_cases':len(selected),'concurrency':args.concurrency,
        'backend':'fixture; validate_plan stub, agent preflight real','retrieval':'fixed passages, no vector search',
        'clock':'wall clock; date-relative schedules not included','generation':'production provider defaults; no fixed seed'}
    results=[]
    semaphore=asyncio.Semaphore(args.concurrency)
    async def one(case,repeat):
        async with semaphore:
            result=await run_case(case,repeat,settings)
            results.append(result)
            save(args.output,metadata,results)
            print(f'{case["id"]} #{repeat}: {"PASS" if result["passed"] else "FAIL"}',flush=True)
    await asyncio.gather(*(one(c,r) for r in range(1,args.repeats+1) for c in selected))
    metadata['finished_at']=datetime.now(timezone.utc).isoformat()
    save(args.output,metadata,results)
    print(json.dumps(summary(results),ensure_ascii=True),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases',type=Path,default=DEFAULT)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--only',nargs='+')
    parser.add_argument('--split',choices=['all','dev','holdout'],default='dev')
    parser.add_argument('--repeats',type=int,default=1)
    parser.add_argument('--concurrency',type=int,default=2)
    parser.add_argument('--output',type=Path,default=ROOT/'.work/benchmarks/latest')
    args=parser.parse_args()
    if args.repeats<1 or not 1<=args.concurrency<=4: parser.error('repeats>=1; concurrency 1..4')
    suite=json.loads(args.cases.read_text(encoding='utf-8'))
    print(json.dumps(validate_suite(suite),ensure_ascii=True),flush=True)
    if args.run: asyncio.run(execute(args,suite))


if __name__=='__main__': main()
