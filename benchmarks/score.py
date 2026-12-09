"""Compute named agent metrics; --judge additionally labels replies via paid API."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from homate_ai.config import Settings
from benchmarks.judge import Judge, CLARIFICATION_VERSION as VERSION, CLARIFICATION_SCHEMA, CLARIFICATION_PROMPT
from benchmarks.metrics import planning_metrics, clarification_metrics, rate


def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


async def label_replies(report, path, model=None):
    settings=Settings(); judge=Judge(settings,model)
    rows=[]; semaphore=asyncio.Semaphore(2)
    async def one(case):
        history=[]
        for turn in case['turns']:
            history.append({'role':'user','content':turn['input']})
            if 'reply' not in turn:
                continue
            row={'case_id':case['id'],'turn':turn['turn'],'repeat':case['repeat'],'input':turn['input']}
            row['reply_sha256']=hashlib.sha256(turn['reply'].encode()).hexdigest()
            try:
                if turn.get('proposal') or turn.get('reply_origin')=='fixture_cancel_status':
                    # Fixture commit replaces the model text with a statement;
                    # don't ask an LLM to classify this as user-facing language.
                    assessment={'requests':[]}
                    row['method']='structured action outcome; fixture reply is not model language'
                else:
                    async with semaphore:
                        assessment=await judge.assess(CLARIFICATION_PROMPT,
                            {'history':history,'reply':turn['reply']},CLARIFICATION_SCHEMA)
                    row['method']='semantic-judge'
                if any(not r['quote'].strip() or r['quote'] not in turn['reply'] for r in assessment['requests']):
                    raise ValueError('Judge evidence is not in reply')
                row.update(assessment,clarification=any(r['kind']=='missing_information' for r in assessment['requests']),
                           confirmation=any(r['kind']=='execution_approval' for r in assessment['requests']))
            except Exception as error:
                row['error_type']=type(error).__name__
            rows.append(row)
            history.append({'role':'assistant','content':turn['reply']})
            write(path,{'version':VERSION,'provider':judge.provider,'model':judge.model,
                'source_fingerprint':fingerprint(report),'human_reviewed':False,'observations':rows,'usage':judge.usage})
    try: await asyncio.gather(*(one(case) for case in report['results']))
    finally: await judge.close()
    return rows


def fingerprint(report):
    return hashlib.sha256(json.dumps(report,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def build_report(report, suite, gold, observations):
    metrics=planning_metrics(report,suite)
    selected={(c['id'],t['turn'],c['repeat']) for c in report['results'] for t in c['turns']}
    labels=[]
    for row in gold['turns']:
        for identifier,turn,repeat in selected:
            if (identifier,turn)==(row['case_id'],row['turn']): labels.append({**row,'repeat':repeat})
    observed={(r['case_id'],r['turn'],r['repeat']):r for r in observations}
    metrics['clarification']=clarification_metrics(labels,observed)
    eligible=[r for r in labels if r['clarification']=='not_needed'
              and 'confirmation' in observed.get((r['case_id'],r['turn'],r['repeat']),{})]
    metrics['unnecessary_confirmation_rate']=rate(sum(observed[(r['case_id'],r['turn'],r['repeat'])]['confirmation'] for r in eligible),
        len(eligible),scope='judge-estimated approval questions on fully specified/answer-only turns',status='judge_estimate')
    metrics['text_latency_ms']=report['summary']['latency_ms']
    metrics['provider_usage']=report['summary']['provider_usage']
    metrics['cost_per_successful_task']={'value':None,'status':'not_measured',
        'reason':'Actual billed cost and end-to-end task outcomes are not available; tokens are not money.'}
    for name in ('task_success_rate','execution_success_rate','unintended_execution_rate'):
        metrics[name]={'value':None,'status':'not_measured',
            'reason':'Planning fixture never executes. Requires intended task outcomes plus independent device observations/ACKs.'}
    return {'version':'named-metrics-v1','scope':'isolated-agent-planning',
        'source_metadata':report['metadata'],'metrics':metrics,
        'judge_observations':len(observations),'judge_errors':sum('error_type' in r for r in observations),
        'labels_version':gold['version'],'notes':[
            'Dialogue score uses automated contracts, not a human semantic or physical success label.',
            'Argument accuracy counts canonical field assignments and targets, not only JSON validity.',
            'Unintended proposal rate includes proposals on any turn, not only reference no-write turns.',
            'Clarification is an LLM estimate; optional labels are excluded and coverage is reported.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--cases',type=Path,default=Path('benchmarks/cases-v2.json'))
    parser.add_argument('--gold',type=Path,default=Path('benchmarks/metric-gold.json'))
    parser.add_argument('--judge',action='store_true')
    parser.add_argument('--judge-model')
    parser.add_argument('--judgements',type=Path)
    parser.add_argument('--output',type=Path,default=Path('.work/benchmarks/named-metrics.json'))
    args=parser.parse_args()
    report,suite,gold=read(args.report),read(args.cases),read(args.gold)
    if gold['suite_sha256']!=hashlib.sha256(args.cases.read_bytes()).hexdigest():
        parser.error('Gold labels belong to a different corpus')
    scored_suite=report.get('regrading',{}).get('suite_sha256') or report['metadata'].get('suite_sha256')
    if scored_suite!=gold['suite_sha256']:
        parser.error('Report and corpus differ; regrade explicitly before comparing oracles')
    path=args.judgements or args.output.with_name('clarification-judgements-'+VERSION+'.json')
    # Offline replay preserves the recorded judge version, rather than silently
    # treating historical labels as output from the latest prompt.
    if not args.judge and path.exists() and read(path).get('source_fingerprint')!=fingerprint(report):
        parser.error('Judgements are not bound to this report')
    observations=asyncio.run(label_replies(report,path,args.judge_model)) if args.judge else (read(path)['observations'] if path.exists() else [])
    result=build_report(report,suite,gold,observations)
    if report.get('regrading'): result['regrading']=report['regrading']
    result['report_sha256']=hashlib.sha256(args.report.read_bytes()).hexdigest()
    result['labels_sha256']=hashlib.sha256(args.gold.read_bytes()).hexdigest()
    result['scoring_source_sha256']=hashlib.sha256(Path(__file__).read_bytes()+Path(__file__).with_name('metrics.py').read_bytes()).hexdigest()
    if path.exists():
        recorded=read(path)
        result['judge']={key:recorded[key] for key in ('version','provider','model','human_reviewed','source_fingerprint')}
        result['judge_source_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    write(args.output,result)
    print(json.dumps(result['metrics'],ensure_ascii=True),flush=True)


if __name__=='__main__': main()
