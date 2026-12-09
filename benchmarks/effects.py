"""Independent effect oracle; never calls the agent validator or a model judge."""
from copy import deepcopy


def writes(step, devices):
    if step['tool']!='control_device': raise ValueError('Non-device step')
    a=step['arguments']; d=devices[a['device_id']]; action=a['action']; p=a.get('parameters',{})
    controls={c['key']:c for c in d['controls']}
    if action in {'turn_on','turn_off'}:
        if 'power' in controls: return {'power':action=='turn_on'}
        level=next(c for c in controls.values() if c['type']=='level' and 0 in c['levels'])
        return {level['key']:0 if action=='turn_off' else min(n for n in level['levels'] if n>0)}
    if action in {'start_recording','stop_recording'}: return {'recording':action=='start_recording'}
    if action in {'open','close'}:
        return {**({'position':100 if action=='open' else 0} if 'position' in controls else {}),
                **({'preset':'open' if action=='open' else 'closed'} if 'preset' in controls else {})}
    if action in {'lock','unlock'}: return {'locked':action=='lock'}
    if action.startswith('set_'):
        key=action[4:]
        return {**({'power':True} if key in {'temperature','brightness','volume'} and 'power' in controls else {}),key:p[key]}
    raise ValueError('Unknown action')


def equivalent(expected, actual, snapshot, ordered=False):
    if any(s['tool']!='control_device' for s in expected+actual):
        def canonical(step):
            name, arguments = step['tool'], deepcopy(step['arguments'])
            if name in {'set_scene_enabled', 'set_schedule_enabled'}:
                kind = 'scene' if name == 'set_scene_enabled' else 'schedule'
                if set(arguments) == {kind + '_id', 'enabled'}:
                    name = 'update_' + kind
                    arguments = {kind + '_id': arguments[kind + '_id'], 'changes': {'enabled': arguments['enabled']}}
            return {'tool': name, 'arguments': arguments}
        return [canonical(s) for s in actual] == [canonical(s) for s in expected]
    devices={d['id']:d for d in snapshot['devices']}
    initial={i:deepcopy(d['state']) for i,d in devices.items()}
    target=deepcopy(initial); actual_state=deepcopy(initial)
    permitted=set(); desired_order=[]; observed_order=[]
    try:
        for step in expected:
            identifier=step['arguments']['device_id']; delta=writes(step,devices)
            if not delta: return False
            target[identifier].update(delta)
            permitted.update((identifier,key,value) for key,value in delta.items())
            desired_order.extend((identifier,key,value) for key,value in delta.items())
        for step in actual:
            identifier=step['arguments']['device_id']; delta=writes(step,devices)
            if not delta: return False
            # Unrelated writes and intermediate opposite effects fail even if
            # a later step happens to restore the desired final state.
            if any((identifier,key,value) not in permitted for key,value in delta.items()): return False
            actual_state[identifier].update(delta)
            observed_order.extend((identifier,key,value) for key,value in delta.items())
        if target!=actual_state: return False
        if ordered:
            def compact(items):
                output=[]
                for item in items:
                    if not output or output[-1]!=item: output.append(item)
                return output
            if compact(desired_order)!=compact(observed_order): return False
        return True
    except (KeyError,ValueError,StopIteration,TypeError):
        return False
