"""Oracle revision only: identical utterances; old corpora/results stay frozen."""
import json
from copy import deepcopy
from pathlib import Path


def build():
    suite = deepcopy(json.loads(Path(__file__).with_name('cases-v2.json').read_text(encoding='utf-8')))
    suite.update(version='planning-v3', parent_version='planning-v2', oracle_revision='effects-v2')
    for case in suite['cases']:
        for turn in case['turns']:
            if any(s['tool'] in {'set_scene_enabled', 'set_schedule_enabled'} for s in turn['expect'].get('steps', [])):
                turn['expect']['oracle'] = 'effects'
            # The reference control labels also describe the discrete levels.
            # This is authored evaluation data, never imported by the agent.
            if case['id'] == 'everyday-19' and turn['text'] == 'Còn trong HomeMate thì chỉnh được mức nào?':
                turn['expect']['reply_any'] += ['Tắt, Nhẹ, Vừa, Mạnh', '0–3', '0-3']
    return suite


if __name__ == '__main__':
    Path(__file__).with_name('cases-v3.json').write_text(json.dumps(build(), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
