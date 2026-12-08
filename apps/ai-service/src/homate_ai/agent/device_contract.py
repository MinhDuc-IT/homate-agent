"""Expose API actions from backend controls, never from user wording or names."""
from copy import deepcopy


def action_contracts(device):
    controls = {c['key']: c for c in device['controls']}
    actions = []
    def add(name, properties=None, required=None):
        actions.append({'action':name, 'parameters':{'type':'object',
            'properties':properties or {}, 'required':required or [], 'additionalProperties':False}})
    if controls.get('power',{}).get('type')=='toggle' or any(
            c['type']=='level' and 0 in c['levels'] and any(v>0 for v in c['levels']) for c in controls.values()):
        add('turn_on'); add('turn_off')
    if 'recording' in controls:
        add('start_recording'); add('stop_recording')
    if 'position' in controls or 'preset' in controls:
        add('open'); add('close')
    for key,control in controls.items():
        kind=control['type']
        if kind=='action':
            add(key)
            continue
        if key in {'power','recording'}: continue
        if kind in {'range','step'}:
            value={'type':'number','minimum':control['min'],'maximum':control['max']}
            if control.get('step') is not None:
                value['description']=f'Step {control["step"]}, starting at {control["min"]}'
        elif kind=='level': value={'type':'number','enum':control['levels']}
        elif kind=='enum': value={'type':'string','enum':[v['value'] for v in control['options']]}
        elif kind=='toggle': value={'type':'boolean'}
        else: continue
        add('set_'+key,{key:value},[key])
    return actions


def with_contracts(snapshot):
    result=deepcopy(snapshot)
    for device in result['devices']:
        device['supported_actions']=action_contracts(device)
    return result
