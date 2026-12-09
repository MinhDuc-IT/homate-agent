"""Regrade saved observations without provider calls or changing original reports."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from benchmarks.fixtures import Backend
from benchmarks.run import check, summary


def regrade(report, suite, *, suite_sha256=None):
    cases={c['id']:c for c in suite['cases']}
    output=deepcopy(report)
    output['results']=[]
    for original in report['results']:
        if original['id'] not in cases:
            continue
        case=cases[original['id']]
        backend=Backend(case.get('setup'))
        row=deepcopy(original)
        for observed,turn in zip(row['turns'],case['turns'],strict=True):
            if observed['input']!=turn['text']:
                raise ValueError('Cannot regrade different user inputs: '+case['id'])
            for identifier,delta in turn.get('before',{}).items():
                next(d for d in backend.snapshot['devices'] if d['id']==identifier)['state'].update(delta)
            observed['expect']=deepcopy(turn['expect'])
            if 'proposal' in observed:
                response={'reply':observed['reply'],'sources':observed.get('sources',[]),
                          'pending_actions':[{}] if observed.get('pending') else []}
                observed['failures']=check(turn['expect'],response,observed['proposal'],observed['tools'],backend.snapshot)
                observed['passed']=not observed['failures']
        row['passed']=all(t['passed'] for t in row['turns'])
        output['results'].append(row)
    output['summary']=summary(output['results'])
    output['regrading']={'suite_version':suite['version'],'provider_called':False,
        'effects_oracle_sha256':hashlib.sha256(Path(__file__).with_name('effects.py').read_bytes()).hexdigest(),
        'original_suite_sha256':report['metadata'].get('suite_sha256'),
        'suite_sha256':suite_sha256}
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('--cases',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.resolve()==args.report.resolve():
        parser.error('Keep the original report; choose a separate output path')
    result=regrade(json.loads(args.report.read_text(encoding='utf-8')),json.loads(args.cases.read_text(encoding='utf-8')),
                   suite_sha256=hashlib.sha256(args.cases.read_bytes()).hexdigest())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result['summary']))


if __name__=='__main__': main()
