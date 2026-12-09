"""Authoring source for clarification labels; never imported by production."""
import hashlib
import json
from pathlib import Path


def build(path=None):
    path=path or Path(__file__).with_name('cases-v2.json')
    suite=json.loads(path.read_text(encoding='utf-8'))
    # Optional alternatives after a refusal are acceptable but not mandatory.
    optional={(f'single_boundary-{n:02d}',1) for n in (1,2,4,6)}
    optional.update({('everyday-18',1),('everyday-20',1),('everyday-27',1),('everyday-27',2)})
    # "Set speaker to N" can reasonably ask which control is meant.
    optional.update((f'{group}-03',1) for group in ('correction','side_question','cancel'))
    turns=[]
    for case in suite['cases']:
        for index,turn in enumerate(case['turns'],1):
            label='required' if turn['expect'].get('question') else 'not_needed'
            if (case['id'],index) in optional: label='optional'
            turns.append({'case_id':case['id'],'turn':index,'input':turn['text'],
                'clarification':label,'provenance':'authored benchmark expectation; optional refusal/underspecified-control cases reviewed separately'})
    return {'version':'metric-gold-v1','suite_version':suite['version'],
        'suite_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'turns':turns}


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases',type=Path,default=Path(__file__).with_name('cases-v2.json'))
    parser.add_argument('--output',type=Path,default=Path(__file__).with_name('metric-gold.json'))
    args=parser.parse_args()
    result=build(args.cases)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
