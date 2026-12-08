from copy import deepcopy
from jsonschema import Draft202012Validator
import pytest
from homate_ai.agent.device_contract import action_contracts, with_contracts


@pytest.mark.parametrize('identifier', ['some-camera', 'unseen-hardware-482'])
def test_recording_actions_come_from_controls_not_device_name(identifier):
    actions={a['action']:a['parameters'] for a in action_contracts({
        'id':identifier,'kind':'anything','controls':[{'key':'recording','type':'toggle'}]})}
    assert set(actions)=={'start_recording','stop_recording'}
    assert Draft202012Validator(actions['stop_recording']).is_valid({})
    assert not Draft202012Validator(actions['stop_recording']).is_valid({'recording':False})


def test_contract_uses_unseen_control_bounds_and_discrete_values():
    device={'controls':[{'key':'speed','type':'level','levels':[0,2,5]},
                        {'key':'temperature','type':'range','min':19,'max':31}]}
    actions={a['action']:a['parameters'] for a in action_contracts(device)}
    assert Draft202012Validator(actions['set_speed']).is_valid({'speed':5})
    assert not Draft202012Validator(actions['set_speed']).is_valid({'speed':3})
    assert actions['set_temperature']['properties']['temperature']['minimum']==19
    assert actions['set_temperature']['properties']['temperature']['maximum']==31


def test_enrichment_does_not_mutate_backend_snapshot():
    original={'devices':[{'id':'x','controls':[{'key':'power','type':'toggle'}]}]}
    saved=deepcopy(original)
    assert with_contracts(original)['devices'][0]['supported_actions']
    assert original==saved
