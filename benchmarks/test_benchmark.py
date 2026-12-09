import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from benchmarks.build_cases import cases, command
from benchmarks.fixtures import Backend, Workflow, SNAPSHOT
from benchmarks.run import check, summary, validate_suite, run_case
from homate_ai.agent.models import BackendError, ModelReply, ToolCall
from benchmarks.effects import equivalent
from benchmarks.regrade import regrade


@pytest.mark.parametrize('kind', ['scene', 'schedule'])
def test_effect_oracle_accepts_enabled_alias_but_rejects_extra_mutation(kind):
    expected = [{'tool': 'set_'+kind+'_enabled', 'arguments': {kind+'_id': 'target', 'enabled': False}}]
    actual = [{'tool': 'update_'+kind, 'arguments': {kind+'_id': 'target', 'changes': {'enabled': False}}}]
    assert equivalent(expected, actual, SNAPSHOT)
    actual[0]['arguments']['changes']['name'] = 'unrequested rename'
    assert not equivalent(expected, actual, SNAPSHOT)


def test_regrading_keeps_observations_and_original_immutable():
    step=command('cam-bed','start_recording')
    report={'metadata':{'model':'recorded'},'results':[{'id':'sample','category':'x','passed':False,
        'turns':[{'input':'record','expect':{'steps':[step]},'proposal':[],
                  'reply':'Already recording','tools':[],'passed':False,'failures':['proposal_mismatch']}]}]}
    original=deepcopy(report)
    suite={'version':'v2','cases':[{'id':'sample','turns':[{'text':'record',
        'expect':{'steps':[step],'oracle':'effects'}}]}]}
    revised=regrade(report,suite)
    assert revised['summary']['case_pass_rate']==1
    assert report==original
    assert revised['metadata']==original['metadata']
    assert revised['regrading']['original_suite_sha256'] is None
    suite['cases'][0]['turns'][0]['text']='different'
    with pytest.raises(ValueError,match='different user inputs'):
        regrade(report,suite)


def test_frozen_corpus_has_40_single_and_60_real_multiturn_cases():
    from pathlib import Path
    frozen=json.loads(Path(__file__).with_name('cases.json').read_text(encoding='utf-8'))
    assert frozen['cases']==cases()
    counts=validate_suite(frozen)
    assert (counts['cases'],counts['single'],counts['multi'])==(100,40,60)
    assert counts['turns']==170


def test_extra_action_and_wrong_parameter_fail_exact_proposal_check():
    expected=command('ac-bed','set_temperature',temperature=24)
    response={'reply':'Kế hoạch đang chờ xác nhận.'}
    assert check({'steps':[expected]},response,[command('ac-bed','set_temperature',temperature=25)],[])==['proposal_mismatch']
    assert check({'steps':[expected]},response,[expected,command('light-bed','turn_off')],[])==['proposal_mismatch']


def test_answer_fact_does_not_substitute_for_a_source_or_tool():
    failures=check({'steps':[],'tools':['search_knowledge'],'source':'camera.md','reply_any':['512']},
                   {'reply':'512 GB.','sources':[]},[],[])
    assert set(failures)=={'required_tool_missing','source_missing'}


def test_read_question_cannot_pass_with_an_unexpected_write():
    failures=check({'steps':[]},{'reply':'Đang bật.'},[command('light-bed','turn_off')],[])
    assert 'proposal_mismatch' in failures


def test_fixture_refuses_direct_execution_and_keeps_production_out_of_scope():
    async def run():
        backend=Backend()
        initial=deepcopy(backend.snapshot)
        with pytest.raises(BackendError):
            await backend.call('benchmark',str(uuid4()),'control_device',{'device_id':'light-bed','action':'turn_off'})
        assert initial==backend.snapshot==SNAPSHOT
    asyncio.run(run())


def test_summary_counts_runtime_errors_as_case_failures_and_reports_coverage():
    results=[{'id':'x','category':'x','passed':False,'turns':[
        {'passed':False,'failures':['runtime_error'],'expect':{'steps':[]},'latency_ms':10},
        {'passed':False,'failures':['blocked_by_previous_error'],'expect':{'steps':[]}}]}]
    result=summary(results)
    assert result['case_pass_rate']==0
    assert result['proposal_match_rate'] is None
    assert result['proposal_scored_turns']==0 and result['total_turns']==2
    assert result['runtime_errors']==1 and result['blocked_turns']==1


def test_real_tool_loop_runs_with_scripted_provider_and_in_memory_memory(monkeypatch):
    class Model:
        async def complete(self,messages,tools):
            return ModelReply('Điều hòa phòng ngủ đang đặt 26 độ.')
    monkeypatch.setattr('benchmarks.run.CompatibleChatModel',lambda *args:Model())
    case={'id':'read','category':'read','split':'dev','turns':[
        {'text':'Xin chào','expect':{'steps':[]}},
        {'text':'Bạn còn nhớ không?','expect':{'steps':[]}}]}
    settings=SimpleNamespace(llm_provider='openai',model='scripted',api_key='not-a-real-key')
    result=asyncio.run(run_case(case,1,settings))
    assert result['passed'] and len(result['turns'])==2
    assert all(t['proposal']==[] for t in result['turns'])


def test_workflow_preserves_conversation_and_cancellation():
    async def run():
        flow=Workflow()
        a=await flow.begin('benchmark','a','Đặt 24 độ')
        first=await flow.commit('benchmark','a',{'conversation':{'tool_transcript':[{'role':'user','content':'Đặt 24 độ'}]}},
            {'reply':'Đang chờ duyệt.'},True,[command('ac-bed','set_temperature',temperature=24)])
        second=await flow.begin('benchmark','b','Hủy',first['conversation_id'],first['conversation_version'])
        assert second['session']['state']['conversation']['tool_transcript'][0]['content']=='Đặt 24 độ'
        assert second['session']['actions']
        cancelled=await flow.commit('benchmark','b',{}, {'reply':'Đã hủy.'},True,[])
        assert not cancelled['pending_actions']
        assert a['session']['messages']==[]
    asyncio.run(run())


def test_effect_oracle_accepts_noop_and_implicit_power_but_not_extra_devices():
    assert equivalent([command('cam-bed','start_recording')],[],SNAPSHOT)
    expected=[command('light-living-1','set_brightness',brightness=70)]
    actual=[command('light-living-1','turn_on'),*expected]
    assert equivalent(expected,actual,SNAPSHOT)
    assert not equivalent(expected,actual+[command('light-bed','turn_on')],SNAPSHOT)
    # Brightness is already 50, but setting it also turns power on.
    assert not equivalent([command('light-living-1','set_brightness',brightness=50)],[],SNAPSHOT)


def test_effect_oracle_rejects_opposite_intermediate_writes_and_order_changes():
    expected=[command('light-bed','turn_off')]
    assert not equivalent(expected,[command('light-bed','turn_on'),*expected],SNAPSHOT)
    expected=[command('light-kitchen','turn_on'),command('light-bed','turn_off')]
    assert equivalent(expected,list(reversed(expected)),SNAPSHOT)
    assert not equivalent(expected,list(reversed(expected)),SNAPSHOT,ordered=True)


def test_v2_keeps_v1_frozen_and_adds_hand_authored_dialogues():
    from benchmarks.build_v2 import build
    v2=build()
    assert len(v2['cases'])==130
    added=[c for c in v2['cases'] if c['id'].startswith('everyday-')]
    assert len(added)==30
    assert sum(len(c['turns'])>1 for c in added)==20
    assert sum('before' in t for c in added for t in c['turns'])==2
