import asyncio
import json
from uuid import uuid4
import pytest
from homate_ai.agent.tool_agent import ToolConversationAgent, AGENT_TOOLS
from homate_ai.agent.models import ModelReply, ToolCall, AgentUnavailable
from test_runtime import Backend, Model as ScriptedModel, Workflow, chat


class Model(ScriptedModel):
    """Scripted voice responses use the same typed completion as production."""
    async def complete(self, messages, tools):
        reply = await super().complete(messages, tools)
        if not reply.calls and any(t['function']['name'] == 'finish_voice_turn' for t in tools):
            return call('finish_voice_turn', reply=reply.text, expect_reply=False, close_session=False)
        return reply


def call(name, **arguments):
    if name == 'finish_voice_turn':
        arguments.setdefault('purpose', 'answer')
    return ModelReply('', [ToolCall(str(uuid4()), name, arguments)])


def test_execution_review_without_backend_plan_is_corrected_before_any_offer():
    model = Model([call('finish_voice_turn', reply='Mở khóa nhé?', expect_reply=True,
                        close_session=False, purpose='review_plan'), plan()])
    result, workflow = voice_chat(model, {'pending_plan': None})
    assert result['pending_actions'][0]['status'] == 'pending'
    assert len(workflow.commits) == 1 and workflow.commits[0]['steps']
    assert 'No current backend pending_plan' in model.messages[1][-1]['content']
    assert 'Mở khóa nhé?' not in result['reply']


def test_review_of_existing_plan_is_bound_to_backend_id_and_version():
    pending = {'id': str(uuid4()), 'version': 7, 'heard': True}
    result, workflow = voice_chat(Model([call('finish_voice_turn', reply='Model draft is not a review.',
        purpose='review_plan', expect_reply=True, close_session=False)]), {'pending_plan': pending})
    assert result['_voice']['review_plan'] == {'id': pending['id'], 'version': 7}
    assert not workflow.commits[0]['steps']


def test_free_text_voice_offer_is_not_delivered_and_requires_typed_completion():
    model = ScriptedModel([ModelReply('Mở khóa nhé?'),
        call('finish_voice_turn', purpose='clarification', reply='Bạn muốn chọn cửa nào?',
             expect_reply=True, close_session=False)])
    result, workflow = voice_chat(model, {'pending_plan': None})
    assert result['reply'] == 'Bạn muốn chọn cửa nào?'
    assert len(model.messages) == 2 and len(workflow.commits) == 1
    assert not result['pending_actions']


def plan(temperature=24, device='ac-bed'):
    return call('propose_plan', steps=[{'tool': 'control_device',
        'arguments': {'device_id': device, 'action': 'set_temperature', 'parameters': {'temperature': temperature}}}])


def voice_chat(model, context):
    workflow = Workflow()
    agent = ToolConversationAgent(model, Backend(), workflow)
    return asyncio.run(agent.chat('valid', str(uuid4()), 'đồng ý', [], voice_context=context)), workflow


def test_voice_finishes_with_explicit_listen_intent_without_extra_model_round():
    model = Model([call('finish_voice_turn', reply='Phòng nào bạn nhỉ?', expect_reply=True, close_session=False)])
    result, workflow = voice_chat(model, {'pending_plan': None})
    assert result['reply'] == 'Phòng nào bạn nhỉ?'
    assert result['_voice']['expect_reply'] is True
    assert len(model.messages) == 1
    timings = result['_timing']
    assert sum(e['category'] == 'llm' for e in timings) == 1
    assert any(e['category'] == 'node' and e['name'] == 'commit' for e in timings)
    assert all(set(e) == {'category', 'name', 'ms', 'status'} for e in timings)
    assert all('_timing' not in turn['response'] for turn in workflow.turns.values())


def test_voice_reads_a_new_snapshot_for_each_followup_without_an_extra_model_round():
    class ChangingBackend(Backend):
        async def call(self, *args):
            result = await super().call(*args)
            if args[2] == 'get_home_snapshot':
                result['observation'] = len(self.calls)
            return result
    class CapturingModel(Model):
        async def complete(self, messages, tools):
            assert 'get_home_snapshot' not in {t['function']['name'] for t in tools}
            return await super().complete(messages, tools)
    async def run():
        model = CapturingModel([ModelReply('Đang đặt 26 độ.'), ModelReply('Mình vừa đọc lại trạng thái.')])
        backend, workflow = ChangingBackend(), Workflow()
        agent = ToolConversationAgent(model, backend, workflow)
        first = await agent.chat('valid', str(uuid4()), 'Điều hòa thế nào?', [], voice_context={})
        await agent.chat('valid', str(uuid4()), 'Còn phòng khách?', [], first['conversation_id'],
                         first['conversation_version'], voice_context={})
        assert len(model.messages) == 2 and len(backend.calls) == 2
        assert model.messages[0][-1]['role'] == model.messages[1][-1]['role'] == 'tool'
        assert '"observation": 1' in model.messages[0][-1]['content']
        assert '"observation": 2' in model.messages[1][-1]['content']
        assert '"observation": 1' not in str(model.messages[1])
    asyncio.run(run())


def test_text_refreshes_state_without_model_calling_a_read_tool():
    class ChangingBackend(Backend):
        def __init__(self): super().__init__(); self.reads=0
        async def call(self,*args):
            result=await super().call(*args)
            if args[2]=='get_home_snapshot':
                self.reads+=1
                result['generation']=self.reads
            return result
    async def run():
        backend,workflow=ChangingBackend(),Workflow()
        model=Model([ModelReply('Lượt đầu.'),ModelReply('Lượt tiếp.')])
        agent=ToolConversationAgent(model,backend,workflow)
        first=await agent.chat('valid',str(uuid4()),'Đọc trạng thái',[])
        await agent.chat('valid',str(uuid4()),'Kiểm tra lại',[],first['conversation_id'],first['conversation_version'])
        assert backend.reads==2
        current=model.messages[1][-1]['content']
        assert '"generation": 2' in current
        assert 'supported_actions' in current
        assert not any(m.get('role')=='tool' and '"generation": 1' in m.get('content','') for m in model.messages[1])
    asyncio.run(run())


def test_unknown_knowledge_device_id_is_corrected_before_search():
    class Retriever:
        def __init__(self): self.ids=[]
        async def retrieve(self,token,query,device_id=None):
            self.ids.append(device_id)
            return []
    retriever=Retriever()
    model=Model([call('search_knowledge',query='manual',device_id='invented-id'),
                 call('search_knowledge',query='manual',device_id='fan-bed'),ModelReply('Chưa có nguồn.')])
    chat(ToolConversationAgent(model,Backend(),Workflow(),retriever),'Tìm hướng dẫn cho quạt phòng ngủ')
    assert retriever.ids==['fan-bed']
    assert 'Unknown device_id' in model.messages[1][-1]['content']


def test_voice_commits_a_validated_proposal_without_a_redundant_model_round():
    async def run():
        model, workflow = Model([plan()]), Workflow()
        result = await ToolConversationAgent(model, Backend(), workflow).chat(
            'valid', str(uuid4()), 'Đặt điều hòa phòng ngủ 24 độ', [], voice_context={})
        assert len(model.messages) == 1
        assert len(workflow.commits) == 1
        assert workflow.commits[0]['steps'][0]['arguments']['parameters']['temperature'] == 24
        assert result['pending_actions'][0]['status'] == 'pending'
    asyncio.run(run())


def test_voice_records_only_the_server_bound_spoken_plan_version():
    identifier = str(uuid4())
    model = Model([call('decide_pending_plan', approved=True),
                   call('finish_voice_turn', reply='Mình kiểm tra yêu cầu nhé.', expect_reply=False, close_session=False)])
    result, workflow = voice_chat(model, {'pending_plan': {'id': identifier, 'version': 9, 'heard': True}})
    assert result['_voice']['decision'] == {'id': identifier, 'version': 9, 'approved': True}
    assert not workflow.commits[-1]['steps']


def test_unheard_plan_cannot_be_confirmed_and_text_chat_has_no_voice_tool():
    model = Model([call('decide_pending_plan', approved=True),
                   call('finish_voice_turn', reply='Mình đọc lại yêu cầu nhé.', expect_reply=True, close_session=False)])
    result, _ = voice_chat(model, {'pending_plan': {'id': str(uuid4()), 'version': 1, 'heard': False}})
    assert {'tool': 'decide_pending_plan', 'status': 'error'} in result['trace']
    assert 'decision' not in result['_voice']
    model = Model([call('decide_pending_plan', approved=True), ModelReply('Bạn xác nhận trên thẻ thao tác nhé.')])
    result = chat(ToolConversationAgent(model, Backend(), Workflow()), 'đồng ý')
    assert {'tool':'decide_pending_plan','status':'error'} in result['trace'] and '_voice' not in result


def test_attempting_to_revise_a_plan_invalidates_an_earlier_decision_in_same_utterance():
    model = Model([call('decide_pending_plan', approved=True), plan(99),
                   call('finish_voice_turn', reply='Bạn muốn đổi nhiệt độ bao nhiêu?', expect_reply=True, close_session=False)])
    result, workflow = voice_chat(model, {'pending_plan': {'id': str(uuid4()), 'version': 1, 'heard': True}})
    assert 'decision' not in result['_voice']
    assert not workflow.commits[-1]['steps']


def test_tool_loop_observes_results_then_answers_without_interpretation_labels():
    model = Model([call('get_home_snapshot'), ModelReply('Đang đặt 26°C.')])
    workflow = Workflow()
    result = chat(ToolConversationAgent(model, Backend(), workflow), 'Điều hòa đang bao nhiêu độ?')
    assert result['trace'] == [{'tool': 'get_home_snapshot', 'status': 'success'}] * 2
    assert any(m['role'] == 'tool' and 'temperature' in m['content'] for m in model.messages[1])
    assert 'submit_interpretation' not in str(model.messages)
    assert not result['pending_actions']
    assert not workflow.commits[-1]['steps']


def test_backend_conflict_is_returned_to_model_without_staging():
    class ConflictingBackend(Backend):
        async def call(self, token, request_id, name, arguments):
            if name == 'validate_plan':
                return {'valid': False, 'issues': [{'code': 'device_conflict', 'policy': 'ask',
                    'device_id': 'ac-bed', 'conflicts_with': 'heater', 'message': 'Bạn muốn dùng thiết bị nào?'}]}
            return await super().call(token, request_id, name, arguments)
    model = Model([plan(), ModelReply('Máy sưởi đang bật. Bạn muốn chuyển sang điều hòa không?')])
    workflow = Workflow()
    result = chat(ToolConversationAgent(model, ConflictingBackend(), workflow), 'Bật điều hòa')
    assert not workflow.commits[-1]['steps'] and not result['pending_actions']
    assert 'device_conflict' in model.messages[-1][-1]['content']


def test_fragment_and_read_followup_use_saved_tool_transcript_after_reload():
    workflow = Workflow()
    first_agent = ToolConversationAgent(Model([call('get_home_snapshot'), ModelReply('Bạn muốn xem phòng nào?')]), Backend(), workflow)
    first = chat(first_agent, 'Điều hòa bao nhiêu độ?')
    model = Model([call('get_home_snapshot'), ModelReply('Phòng ngủ đang đặt 26°C.')])
    second = chat(ToolConversationAgent(model, Backend(), workflow), 'phòng ngủ', first)
    messages = model.messages[0]
    assert any(m['role'] == 'tool' for m in messages)
    assert any(m.get('content') == 'Bạn muốn xem phòng nào?' for m in messages)
    assert [m['content'] for m in messages if m['role']=='user'][-1] == 'phòng ngủ'
    assert messages[-1]['role']=='tool'
    assert second['reply'] == 'Phòng ngủ đang đặt 26°C.'


def test_write_plan_is_validated_and_only_prepared_not_executed():
    backend, workflow = Backend(), Workflow()
    agent = ToolConversationAgent(Model([call('get_home_snapshot'), plan(), ModelReply('Đã giảm rồi.')]), backend, workflow)
    result = chat(agent, 'Giảm nó 2 độ')
    assert result['pending_actions']
    assert 'Chưa có thay đổi' in result['reply']
    assert all(name != 'control_device' for name, _ in backend.calls)
    assert workflow.commits[-1]['steps'][0]['expected_state']['ac-bed']['temperature'] == 26


def test_invalid_tool_arguments_return_to_model_for_correction():
    model = Model([call('get_home_snapshot', home_id='foreign'), call('get_home_snapshot'), ModelReply('26°C.')])
    backend = Backend()
    result = chat(ToolConversationAgent(model, backend, Workflow()), 'Đọc thiết bị')
    assert {'tool':'get_home_snapshot','status':'error'} in result['trace']
    assert 'invalid_arguments' in model.messages[1][-1]['content']
    assert backend.calls == [('get_home_snapshot', {})] * 2


@pytest.mark.parametrize('device,temperature', [('foreign-device', 24), ('ac-bed', 99)])
def test_invalid_plan_never_reaches_preparation(device, temperature):
    model = Model([plan(temperature, device), ModelReply('Bạn kiểm tra lại thiết bị nhé.')])
    workflow = Workflow()
    result = chat(ToolConversationAgent(model, Backend(), workflow), 'Điều chỉnh')
    assert not result['pending_actions']
    assert not workflow.commits[-1]['steps']
    assert 'needs_correction' in model.messages[1][-1]['content']


def test_plan_batch_is_atomic_when_later_step_is_invalid():
    good, bad = plan().calls[0].arguments['steps'][0], plan(99).calls[0].arguments['steps'][0]
    workflow = Workflow()
    model = Model([call('propose_plan', steps=[good, bad]), ModelReply('Giá trị chưa hợp lệ.')])
    result = chat(ToolConversationAgent(model, Backend(), workflow), 'Hai thao tác')
    assert not result['pending_actions'] and not workflow.commits[-1]['steps']
    failure = json.loads(model.messages[1][-1]['content'])
    assert failure['executed'] is False
    assert failure['execution_state'] == 'not_started'
    assert failure['accepted_steps'] == []
    assert failure['next'] == 'correct_full_plan_or_clarify_scope'


def test_side_question_keeps_pending_plan_then_cancel_invalidates_it():
    workflow = Workflow()
    model = Model([plan(), call('get_home_snapshot'), ModelReply('Đang đặt 26°C.'),
                   call('cancel_pending_request'), ModelReply('Đã hủy')])
    agent = ToolConversationAgent(model, Backend(), workflow)
    first = chat(agent, 'Đặt 24 độ')
    second = chat(agent, 'Khoan, hiện đang bao nhiêu?', first)
    assert second['pending_actions'][0]['id'] == first['pending_actions'][0]['id']
    third = chat(agent, 'Thôi hủy', second)
    assert not third['pending_actions']
    assert workflow.commits[-1]['invalidate']


def test_model_cannot_bypass_plan_by_calling_backend_write_tool():
    workflow = Workflow()
    result = chat(ToolConversationAgent(Model([call('control_device', device_id='ac-bed', action='turn_on', parameters={}),
                                            ModelReply('Cần đề xuất kế hoạch.')]), Backend(), workflow), 'Bật điều hòa')
    assert {'tool':'control_device','status':'error'} in result['trace'] and not result['pending_actions']
    assert 'control_device' not in {t['function']['name'] for t in AGENT_TOOLS}


def test_member_cannot_stage_admin_plan():
    workflow = Workflow()
    model = Model([call('propose_plan', steps=[{'tool': 'delete_scene', 'arguments': {'scene_id': 'night'}}]), ModelReply('Bạn chưa có quyền.')])
    result = chat(ToolConversationAgent(model, Backend(role='member'), workflow), 'Xóa kịch bản')
    assert not result['pending_actions']
    assert 'permission_denied' in model.messages[1][-1]['content']


def test_repeated_tool_requests_have_bounded_loop_and_release_lease():
    workflow = Workflow()
    agent = ToolConversationAgent(Model([call('get_home_snapshot') for _ in range(10)]), Backend(), workflow)
    with pytest.raises(AgentUnavailable) as error:
        chat(agent, 'Xem thiết bị')
    assert error.value.code == 'agent_step_limit'
    assert workflow.aborts and not workflow.commits


def test_http_chat_uses_native_tool_graph():
    from fastapi.testclient import TestClient
    from homate_ai.bootstrap import create_app
    from homate_ai.config import Settings
    workflow = Workflow()
    app = create_app(Settings(_env_file=None), model=Model([call('get_home_snapshot'), ModelReply('26°C.')]),
                     backend=Backend(), workflow=workflow)
    with TestClient(app) as client:
        r = client.post('/api/ai/chat', headers={'Authorization': 'Bearer valid'},
                        json={'request_id': str(uuid4()), 'text': 'Xem nhiệt độ'})
        assert r.status_code == 200
        assert r.json()['trace'] == [{'tool': 'get_home_snapshot', 'status': 'success'}] * 2
        assert 'analysis' not in r.json()


def test_invalid_revision_cannot_commit_previous_staged_plan():
    workflow = Workflow()
    model = Model([ModelReply('', [*plan().calls, *call('propose_plan', steps=[]).calls]), ModelReply('Cần làm rõ yêu cầu.')])
    result = chat(ToolConversationAgent(model, Backend(), workflow), 'Điều chỉnh')
    assert not result['pending_actions'] and not workflow.commits[-1]['steps']


def test_valid_text_plan_finishes_without_another_model_decision():
    model=Model([plan(),call('cancel_pending_request')])
    workflow=Workflow()
    result=chat(ToolConversationAgent(model,Backend(),workflow),'Đặt 24 độ')
    assert len(model.messages)==1
    assert result['pending_actions'] and workflow.commits[-1]['steps']


def test_replayed_request_does_not_call_model_or_duplicate_plan():
    workflow = Workflow()
    agent = ToolConversationAgent(Model([plan(), ModelReply('Chờ xác nhận')]), Backend(), workflow)
    identifier = str(uuid4())
    first = chat(agent, 'Đặt 24 độ', identifier=identifier)
    second = chat(agent, 'Đặt 24 độ', identifier=identifier)
    assert second == first
    assert len(workflow.commits) == 1


def test_rag_tool_results_and_sources_reach_final_reply():
    class Retriever:
        async def retrieve(self, token, query, device_id=None):
            return [{'chunk_id': 'chunk', 'content': 'Hướng dẫn sử dụng', 'title': 'Tài liệu'}]
    model = Model([call('search_knowledge', query='Cách dùng'), ModelReply('Theo hướng dẫn [1].')])
    result = chat(ToolConversationAgent(model, Backend(), Workflow(), retriever=Retriever()), 'Hướng dẫn dùng')
    assert result['sources'][0]['citation'] == 1
    assert 'Hướng dẫn sử dụng' in model.messages[1][-1]['content']
