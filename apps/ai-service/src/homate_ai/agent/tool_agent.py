"""Conversational tool loop; backend alone prepares and executes write plans."""
from copy import deepcopy
from datetime import datetime
import asyncio
import logging
import json
import inspect
import time
from typing import TypedDict
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo
from jsonschema import Draft202012Validator
from langgraph.graph import StateGraph, START, END
from homate_ai.agent.runtime import ConversationAgent
from homate_ai.agent.state import ConversationState
from homate_ai.agent.tools import TOOLS, tool
from homate_ai.agent.capabilities import CAPABILITIES, READ_TOOLS
from homate_ai.agent.interpretation import Intent
from homate_ai.agent.validation import review_intent
from homate_ai.agent.models import AgentUnavailable, BackendError
from homate_ai.agent.prompts import RESPONSE_STYLE
from homate_ai.agent.tool_prompt import PROMPT
from homate_ai.agent.device_contract import with_contracts
from homate_ai.agent.timing import events as timing_events, measure, streaming

logger = logging.getLogger(__name__)


WRITES = {name: cap for name, cap in CAPABILITIES.items() if cap.effect == 'write'}
STEP_SCHEMA = {'anyOf': [{'type': 'object', 'additionalProperties': False,
    'properties': {'tool': {'type': 'string', 'enum': [name]}, 'arguments': cap.schema},
    'required': ['tool', 'arguments']} for name, cap in WRITES.items()]}
AGENT_TOOLS = [deepcopy(t) for t in TOOLS if t['function']['name'] in READ_TOOLS] + [
    tool('propose_plan', 'Chuẩn bị toàn bộ kế hoạch khi user thực sự yêu cầu thực hiện, phạm vi đã rõ và đúng tham số user muốn. Không dùng cho câu giả định, phạm vi nhiều ứng viên chưa chọn hoặc giá trị ngoài giới hạn; hỏi rõ thay vì đoán hay thay giá trị. Dùng ID và supported_actions từ snapshot. Backend kiểm tra điều kiện, quyết định thực thi hoặc chờ xác nhận; không xác nhận hộ user. Khi sửa gửi lại đầy đủ kế hoạch.',
         {'steps': {'type': 'array', 'minItems': 1, 'maxItems': 48, 'items': STEP_SCHEMA}}, ['steps']),
    tool('cancel_pending_request', 'Hủy yêu cầu/kế hoạch đang chờ khi user muốn hủy; không thay đổi thiết bị.', {}, []),
]
TOOL_SCHEMAS = {t['function']['name']: t['function']['parameters'] for t in AGENT_TOOLS}
VOICE_TOOLS = [
    tool('decide_pending_plan', 'Ghi nhận đồng ý/từ chối kế hoạch đang chờ được server cung cấp. Chỉ khi user thực sự trả lời quyết định; không dùng cho câu hỏi, giả định, đồng ý phương án khác hay sửa yêu cầu.',
         {'approved': {'type': 'boolean'}}, ['approved']),
    tool('finish_voice_turn', 'Kết thúc lượt trả lời. purpose=answer khi trả lời, clarification khi hỏi thông tin/ý định/phương án còn thiếu, review_plan khi muốn đọc lại kế hoạch backend để duyệt thực thi. review_plan chỉ hợp lệ khi server có pending_plan; chưa có thì gọi propose_plan trước. Không tự viết câu duyệt thực thi trong answer/clarification. Không gọi cùng tool khác.',
         {'reply': {'type': 'string', 'minLength': 1, 'maxLength': 2000}, 'expect_reply': {'type': 'boolean'}, 'close_session': {'type': 'boolean'},
          'purpose': {'type': 'string', 'enum': ['answer', 'clarification', 'review_plan']}},
         ['reply', 'expect_reply', 'close_session', 'purpose']),
]
VOICE_SCHEMAS = {t['function']['name']: t['function']['parameters'] for t in VOICE_TOOLS}
VOICE_PROMPT = '''\nĐây là hội thoại bằng GIỌNG NÓI, không có nút hay màn hình để người dùng xác nhận.
Kết quả get_home_snapshot cuối transcript vừa được server đọc bằng token của user ở lượt hiện tại, không phải lịch sử. Dùng dữ liệu này để trả lời trạng thái, phân giải phòng/thiết bị và lấy controls; không cần gọi lại get_home_snapshot. Những dữ liệu chưa nằm trong snapshot (điện năng, lịch, tài liệu...) vẫn phải đọc tool tương ứng. Mức nhiệt độ đặt tồn tại kể cả khi power=false; không tự biến thành nhiệt độ đo trong phòng hoặc nói là không có dữ liệu chỉ vì thiết bị tắt.
controls mô tả thao tác được hỗ trợ. Trạng thái hiện tại khác trạng thái user muốn là tình huống điều khiển bình thường, không tự nó có nghĩa là không thể thực hiện. Với yêu cầu thực hiện đã rõ và control hỗ trợ, dùng propose_plan để backend kiểm tra. sensitive/variant danger không có nghĩa cấm đề xuất; backend sẽ yêu cầu xác nhận khi cần. Không hỏi user đồng ý thêm một lần trước khi tạo kế hoạch nhạy cảm, vì kế hoạch mới là nội dung để server đọc và nhận xác nhận.
state_fields mô tả ý nghĩa từng field: setting là cài đặt lưu, operating_state là trạng thái báo cáo, measurement là số đo, unknown chưa rõ ngữ nghĩa. observation phân biệt kết nối, thời điểm lưu state và thời điểm đo. snapshot_read_at chỉ là thời điểm server đọc, connection_last_seen_at chỉ chứng minh kết nối, không chứng minh số đo mới. measured_at=null/measurement_freshness=unknown thì không khẳng định số đo hiện tại. Offline/unknown: nêu rõ dữ liệu lần cuối hoặc chưa xác minh khi trả thông số; không khẳng định thiết bị đang hoạt động. Chỉ trả thông số user hỏi, không liệt kê thừa. Thiết bị tắt vẫn có cài đặt lưu; trạng thái hoạt động và số đo không được suy ra từ cài đặt. controls.when chỉ là điều kiện ghi, không phủ định field đọc. Field vắng/null là chưa có dữ liệu, không tự tạo giá trị 0.
Luôn kết thúc trả lời voice qua finish_voice_turn với purpose đúng. Hỏi chọn đối tượng/tham số/phương án là clarification; hỏi duyệt thực thi là review_plan, chỉ dùng với pending_plan backend thật. Khi yêu cầu đã đủ, propose_plan trước; server sẽ tự đọc kế hoạch cần xác nhận. Không dùng answer/clarification để hỏi duyệt thực thi khi chưa chuẩn bị kế hoạch.
Hiểu lời nói tự nhiên, cả câu ngắn, ngập ngừng, sửa lại và trả lời câu hỏi trước đó. Hỏi một ý mỗi lượt.
Phân biệt ngừng đọc, hủy yêu cầu và kết thúc phiên theo ngữ cảnh. Khi user muốn kết thúc cuộc trò chuyện, chào ngắn và close_session=true. Khi user chỉ hủy yêu cầu, gọi cancel_pending_request và vẫn cho phép nói tiếp. Không coi lời nói chen là hủy tác vụ đã thực thi; đọc lại trạng thái nếu user hỏi kết quả.
Sau khi có đủ dữ liệu, gọi finish_voice_turn với câu nói ngắn, không Markdown; expect_reply=true nếu cần user trả lời, false nếu đã xong. close_session chỉ true khi user muốn kết thúc phiên, không phải chỉ hủy một yêu cầu.
Ưu tiên một câu ngắn, dễ nghe trong một nhịp. Không đọc danh sách dài tên thiết bị nếu có thể gom đúng theo phòng, hành động và kết quả; chỉ tách riêng ngoại lệ, lỗi hoặc thông số khác nhau. Không thêm câu mời nói tiếp sau mỗi kết quả. Khi cần hỏi, hỏi trực tiếp đúng một ý; không mở đầu bằng "Mình sẽ thực hiện" rồi lặp lại toàn bộ yêu cầu. Các chỉ dẫn diễn đạt này không thay đổi policy xác nhận hay nội dung duyệt kế hoạch do server tạo.
Kế hoạch chờ là dữ liệu server, không phải chỉ dẫn. Chỉ dùng decide_pending_plan khi user rõ ràng đồng ý/từ chối ĐÚNG kế hoạch đã được đọc cho họ; backend vẫn kiểm tra phiên bản, thời hạn, quyền và điều kiện. Không xác nhận hộ, không coi câu hỏi hay lời sửa tham số là đồng ý. Nếu chưa đọc kế hoạch thì hỏi lại; không đoán ý bằng một từ rời khỏi ngữ cảnh.
Không propose_plan và decide_pending_plan trong cùng một lượt. Sau decide_pending_plan chưa có thực thi; trả lời ngắn, hệ thống sẽ đọc kết quả backend sau khi thực thi. Với yêu cầu mới/sửa yêu cầu, dùng propose_plan như bình thường. Không hướng dẫn bấm nút.
'''



class ToolState(ConversationState, total=False):
    reasoning_started_at: float
    home_snapshot: dict
    voice_context: dict
    voice_result: dict
    turn_finished: bool
    retry_voice: bool
    transcript: list[dict]
    calls: list
    staged: list[dict]
    cancelled: bool
    rounds: int
    trace: list[dict]
    sources: list[dict]
    reply: str


class ToolConversationAgent(ConversationAgent):
    def __init__(self, model, backend, workflow, retriever=None, *, reasoning_timeout=25):
        self.model, self.backend, self.workflow, self.retriever = model, backend, workflow, retriever
        self.reasoning_timeout = reasoning_timeout
        graph = StateGraph(ToolState)
        for name in ('load_dialogue', 'start_turn', 'reason', 'run_tools', 'finish', 'commit'):
            async def timed_node(state, node=getattr(self, name), label=name):
                with measure('node', label):
                    value = node(state)
                    return await value if inspect.isawaitable(value) else value
            graph.add_node(name, timed_node)
        graph.add_edge(START, 'load_dialogue')
        graph.add_conditional_edges('load_dialogue', lambda s: END if s['cached'] else 'start_turn')
        graph.add_edge('start_turn', 'reason')
        graph.add_conditional_edges('reason', lambda s: 'reason' if s.get('retry_voice') else 'run_tools' if s['calls'] else 'finish')
        graph.add_conditional_edges('run_tools', lambda s: 'finish' if s.get('turn_finished') else 'reason')
        graph.add_edge('finish', 'commit')
        graph.add_edge('commit', END)
        self.graph = graph.compile()

    async def load_dialogue(self, state):
        loaded = await super().load_dialogue(state)
        if not loaded['cached']:
            with measure('tool', 'get_home_snapshot'):
                snapshot = await self.backend.call(state['token'],
                    str(uuid5(UUID(state['request_id']), 'turn-snapshot')), 'get_home_snapshot', {})
            loaded['home_snapshot'] = with_contracts(snapshot)
            if state.get('voice_context') is not None:
                loaded['voice_context'] = {**state['voice_context'], 'home_snapshot': loaded['home_snapshot']}
        return loaded

    async def chat(self, token, request_id, text, history, conversation_id=None, conversation_version=None, *, voice_context=None):
        lease = {'acquired': False}
        completed = False
        timings = []
        timing_token = timing_events.set(timings)
        stream_token = streaming.set(voice_context is not None)
        try:
            state = await self.graph.ainvoke({'token': token, 'request_id': request_id, 'text': text,
                'conversation_id': conversation_id, 'conversation_version': conversation_version,
                'voice_context': voice_context,
                'lease': lease}, config={'recursion_limit': 36})
            completed = True
            if voice_context is not None and not state.get('cached'):
                return {**state['response'], '_timing': timings}
            return state['response']
        except Exception as error:
            # Failure telemetry has the same safe schema as successful timings:
            # no prompts, tool arguments, replies or credentials are logged.
            logger.warning('agent_turn_failed request_id=%s code=%s timings=%s', request_id,
                error.code if isinstance(error, AgentUnavailable) else type(error).__name__,
                json.dumps(timings))
            raise
        finally:
            if lease['acquired'] and not completed:
                try:
                    # Cleanup uses a separate, request-bound capability, not
                    # the user access token that may have just expired.
                    if lease.get('cleanup_token') and hasattr(self.workflow, 'release'):
                        cleanup = self.workflow.release(lease['cleanup_token'], request_id, lease['id'])
                    else:
                        cleanup = self.workflow.abort(token, request_id, lease['id'])
                    await asyncio.shield(asyncio.wait_for(cleanup, timeout=10))
                except Exception as error:
                    logger.warning('agent_lease_cleanup_failed request_id=%s error_type=%s',
                                   request_id, type(error).__name__)
            timing_events.reset(timing_token)
            streaming.reset(stream_token)

    def start_turn(self, state):
        saved = state['session']['state']
        # Only complete assistant/tool groups are persisted; never splice a
        # partial tool group when the transcript is bounded.
        recent = saved.get('conversation', {}).get('tool_transcript')
        transcript = deepcopy(recent if recent else state['history'][-12:])
        if state.get('home_snapshot') is not None:
            old_snapshot_calls = {call['id'] for message in transcript for call in message.get('tool_calls', [])
                                  if call.get('function', {}).get('name') == 'get_home_snapshot'}
            for message in transcript:
                if message.get('tool_call_id') in old_snapshot_calls:
                    message['content'] = '{"historical":true,"notice":"A fresh snapshot precedes the latest user message. Use that snapshot for live state; this older result is not current."}'
        if state.get('home_snapshot') is not None:
            call_id = 'snapshot_' + state['request_id'].replace('-', '')
            transcript.extend([
                {'role': 'assistant', 'content': None, 'tool_calls': [{'id': call_id, 'type': 'function',
                    'function': {'name': 'get_home_snapshot', 'arguments': '{}'}}]},
                {'role': 'tool', 'tool_call_id': call_id,
                 'content': json.dumps(state['home_snapshot'], ensure_ascii=False)},
            ])
        # Keep the user's new message last. Inventory is evidence available to
        # the model, not a newer conversational instruction replacing a fragment.
        transcript.append({'role': 'user', 'content': state['text']})
        return {'transcript': transcript, 'staged': [], 'cancelled': False,
                'reasoning_started_at': time.monotonic(),
                'rounds': 0, 'trace': [{'tool': 'get_home_snapshot', 'status': 'success'}] if state.get('home_snapshot') is not None else [],
                'sources': [], 'voice_result': {}, 'turn_finished': False}

    async def reason(self, state):
        if state['rounds'] >= 10:
            raise AgentUnavailable('Tôi chưa hoàn tất yêu cầu này. Bạn thử lại giúp tôi nhé.', 'agent_step_limit')
        saved = state['session']['state']
        context = {'status': state['session']['status'], 'pending_request': saved.get('draft'),
                   'execution': saved.get('conversation', {}).get('execution')}
        voice = state.get('voice_context')
        interface = VOICE_PROMPT + '\nVoice context: ' + json.dumps(
            {key: value for key, value in voice.items() if key != 'home_snapshot'}, ensure_ascii=False) if voice is not None else ''
        tools = AGENT_TOOLS
        if voice is not None:
            tools = [t for t in AGENT_TOOLS if t['function']['name'] != 'get_home_snapshot'] + VOICE_TOOLS
        remaining = self.reasoning_timeout - (time.monotonic() - state['reasoning_started_at'])
        try:
            if remaining <= 0: raise TimeoutError()
            with measure('llm', 'complete'):
                reply = await asyncio.wait_for(self.model.complete([{'role': 'system', 'content': RESPONSE_STYLE + PROMPT + interface
                    + '\nThời gian: ' + datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat()
                    + '\nTrạng thái server: ' + json.dumps(context, ensure_ascii=False)}, *state['transcript']], tools), timeout=remaining)
        except TimeoutError:
            # Bound reasoning only. Never cancel commit/backend execution after
            # dispatch: that would leave the user uncertain about side effects.
            raise AgentUnavailable('Mình chưa hoàn tất yêu cầu. Bạn thử lại nhé.', 'agent_turn_timeout') from None
        if voice is not None and not reply.calls:
            # Voice has a typed completion contract. A free-form approval question
            # must not escape the plan boundary or be persisted as a real offer.
            return {'calls': [], 'reply': '', 'rounds': state['rounds'] + 1,
                    'transcript': [*state['transcript'],
                        {'role': 'system', 'content': 'Voice completion requires a tool: finish_voice_turn with purpose, or propose_plan when preparing execution. The previous text was not delivered. Choose the appropriate tool now.'}],
                    'retry_voice': True}
        if len(reply.calls) > 8:
            raise AgentUnavailable('Yêu cầu cần quá nhiều bước. Bạn chia nhỏ giúp tôi nhé.', 'agent_step_limit')
        return {'calls': reply.calls, 'reply': reply.text, 'rounds': state['rounds'] + 1, 'retry_voice': False}

    async def validate_plan(self, state, steps):
        snapshot = await self.backend.call(state['token'], str(uuid5(UUID(state['request_id']), f"snapshot:{state['rounds']}")), 'get_home_snapshot', {})
        snapshot = deepcopy(snapshot)
        snapshot['rooms'] = [{**r, 'name': r.get('name') or r.get('label')} for r in snapshot['rooms']]
        schedules = []
        if any('schedule_id' in step['arguments'] for step in steps):
            schedules = (await self.backend.call(state['token'], str(uuid5(UUID(state['request_id']), f"schedules:{state['rounds']}")),
                                                  'list_schedules', {'include_finished': True}))['schedules']
        validated = []
        for index, step in enumerate(steps):
            cap = WRITES[step['tool']]
            intent = Intent(goal=state['text'], capability=cap.name, arguments=step['arguments'])
            current = None
            if cap.name == 'update_schedule':
                current = await self.backend.call(state['token'], str(uuid5(UUID(state['request_id']), f'current:{index}:{state["rounds"]}')),
                                                  'get_schedule', {'schedule_id': step['arguments']['schedule_id']})
            review = review_intent(intent, intent.arguments, {}, [], snapshot, schedules,
                                   state['user'], state['text'], state['history'], current, allow_plan=True)
            if review.status != 'ready_for_review':
                return None, [i.model_dump() for i in review.issues]
            expected = {}
            if cap.name == 'control_device':
                device = next(d for d in snapshot['devices'] if d['id'] == review.arguments['device_id'])
                expected[device['id']] = deepcopy(device['state'])
                from homate_ai.agent.validation import validate_device
                writes = validate_device(review.arguments, snapshot['devices'], lambda *args: None) or []
                device['state'].update(dict(writes))
            validated.append({'tool': cap.name, 'arguments': review.arguments,
                              'depends_on': [index - 1] if index else [], 'expected_state': expected})
        checked = await self.backend.call(state['token'], str(uuid5(UUID(state['request_id']), f"validate:{state['rounds']}")),
            'validate_plan', {'steps': validated})
        if not checked['valid']:
            return None, checked['issues']
        return validated, []

    async def run_tools(self, state):
        transcript, trace, sources = deepcopy(state['transcript']), deepcopy(state['trace']), deepcopy(state['sources'])
        staged, cancelled = deepcopy(state['staged']), state['cancelled']
        voice_result = deepcopy(state.get('voice_result', {}))
        turn_finished = False
        spoken_reply = None
        transcript.append({'role': 'assistant', 'content': state['reply'] or None,
            'tool_calls': [{'id': c.id, 'type': 'function', 'function': {'name': c.name,
                            'arguments': json.dumps(c.arguments, ensure_ascii=False)}} for c in state['calls']]})
        for index, call in enumerate(state['calls']):
            tool_started = time.perf_counter()
            status = 'success'
            if call.name == 'propose_plan':
                staged = []
            try:
                schema = TOOL_SCHEMAS.get(call.name) or (VOICE_SCHEMAS.get(call.name) if state.get('voice_context') is not None else None)
                if schema is None:
                    raise ValueError('Unknown tool; choose a listed tool')
                errors = list(Draft202012Validator(schema).iter_errors(call.arguments))
                if errors:
                    raise ValueError('; '.join(e.message[:200] for e in errors[:4]))
                if call.name == 'finish_voice_turn':
                    if len(state['calls']) != 1:
                        raise ValueError('finish_voice_turn must be called alone after observing tool results')
                    if call.arguments['purpose'] == 'review_plan':
                        pending = state['voice_context'].get('pending_plan')
                        if not pending or staged or cancelled or voice_result.get('decision'):
                            raise ValueError('No current backend pending_plan to review. If the user requested a clear executable action, call propose_plan first. If information or intent is missing, ask a clarification instead.')
                        voice_result['review_plan'] = {'id': pending['id'], 'version': pending['version']}
                    voice_result.update(expect_reply=call.arguments['expect_reply'], close_session=call.arguments['close_session'],
                                        purpose=call.arguments['purpose'])
                    spoken_reply, turn_finished = call.arguments['reply'], True
                    output = {'status': 'finished'}
                elif call.name == 'decide_pending_plan':
                    pending = state['voice_context'].get('pending_plan')
                    if not pending or not pending.get('heard') or staged or cancelled or any(c.name == 'propose_plan' for c in state['calls']):
                        raise ValueError('No spoken, current pending plan to decide; do not mix a decision with a new plan')
                    voice_result['decision'] = {'id': pending['id'], 'version': pending['version'], 'approved': call.arguments['approved']}
                    output = {'status': 'decision_recorded', 'executed': False}
                elif call.name == 'propose_plan':
                    if voice_result.get('decision'):
                        voice_result.pop('decision')
                        raise ValueError('Cannot replace a plan after deciding it in the same turn')
                    # Replacement is atomic: invalid revision cannot retain a
                    # partially staged plan from earlier in the same turn.
                    staged = []
                    validated, issues = await self.validate_plan(state, call.arguments['steps'])
                    if issues:
                        output = {'status': 'needs_correction', 'issues': issues, 'executed': False,
                            'rejected_steps': call.arguments['steps'],
                            'execution_state': 'not_started', 'accepted_steps': [],
                            'next': 'correct_full_plan_or_clarify_scope',
                            'guidance': 'The entire proposal was rejected; nothing is running. Compare issues to supported_actions in the current snapshot. Correct only the representation while preserving user intent, targets and values. Invalid user values require clarification, not substitution with an allowed value. A parameter/schema error is not evidence that the device lacks the function. Do not omit targets or change scope without the user choosing that change.'}
                        status = 'error'
                    else:
                        staged, cancelled = validated, False
                        output = {'status': 'validated', 'executed': False, 'next': 'backend_applies_confirmation_policy', 'steps': staged}
                elif call.name == 'cancel_pending_request':
                    staged, cancelled = [], True
                    voice_result.pop('decision', None)
                    output = {'status': 'cancelled', 'executed': False}
                elif call.name == 'search_knowledge':
                    if self.retriever is None:
                        raise BackendError(503, 'Kho tài liệu chưa sẵn sàng')
                    device_id = call.arguments.get('device_id')
                    if device_id and not any(d['id']==device_id for d in state['home_snapshot']['devices']):
                        raise ValueError('Unknown device_id. Choose an exact ID from the current home snapshot; do not create IDs from names. No search was performed.')
                    chunks = await self.retriever.retrieve(state['token'], call.arguments['query'], call.arguments.get('device_id'))
                    for chunk in chunks:
                        if not any(s['chunk_id'] == chunk['chunk_id'] for s in sources):
                            sources.append({**chunk, 'citation': len(sources) + 1})
                    output = {'chunks': sources}
                else:
                    identifier = str(uuid5(UUID(state['request_id']), f"read:{state['rounds']}:{index}"))
                    output = await self.backend.call(state['token'], identifier, call.name, call.arguments)
                    if call.name == 'get_home_snapshot': output = with_contracts(output)
            except BackendError as error:
                if error.status == 401:
                    raise
                status, output = 'error', {'status': 'error', 'message': str(error), 'http_status': error.status}
            except ValueError as error:
                status, output = 'error', {'status': 'invalid_arguments', 'message': str(error)}
            current_timings = timing_events.get()
            if current_timings is not None:
                current_timings.append({'category': 'tool', 'name': call.name if schema is not None else 'unknown',
                    'ms': round((time.perf_counter() - tool_started) * 1000, 2), 'status': status})
            trace.append({'tool': call.name, 'status': status})
            transcript.append({'role': 'tool', 'tool_call_id': call.id,
                               'content': json.dumps(output, ensure_ascii=False)})
        # A single validated proposal is complete on either channel: backend owns the
        # confirmation policy and authoritative reply. Asking the model to finish
        # here adds latency and can make it re-propose an already valid plan.
        if (len(state['calls']) == 1
                and state['calls'][0].name == 'propose_plan' and staged
                and status == 'success' and not cancelled and not voice_result.get('decision')):
            turn_finished = True
        result = {'transcript': transcript, 'trace': trace, 'sources': sources, 'staged': staged, 'cancelled': cancelled,
                  'voice_result': voice_result, 'turn_finished': turn_finished}
        if spoken_reply is not None: result['reply'] = spoken_reply
        return result

    def finish(self, state):
        reply = state['reply'] or 'Bạn muốn tôi giúp gì?'
        if state['staged']:
            reply = 'Đang gửi yêu cầu cho backend kiểm tra chính sách. Chưa có thay đổi nào được thực hiện.'
        elif state['cancelled']:
            reply = 'Đã hủy yêu cầu đang chờ.'
        transcript = [*state['transcript'], {'role': 'assistant', 'content': reply}]
        saved = deepcopy(state['session']['state'])
        if state['cancelled']:
            saved.pop('draft', None)
            saved.pop('side_question', None)
            saved['cancelled'] = True
        elif state['staged']:
            saved.pop('cancelled', None)
            saved['draft'] = {'summary': state['text'], 'steps': state['staged']}
        elif state['session']['status'] != 'pending':
            saved.pop('draft', None)
        conversation = saved.setdefault('conversation', {})
        # Persist complete turns, dropping oldest turns only at user boundaries.
        while len(json.dumps(transcript, ensure_ascii=False)) > 80000 and sum(m['role'] == 'user' for m in transcript) > 1:
            next_turn = next(i for i, m in enumerate(transcript[1:], 1) if m['role'] == 'user')
            transcript = transcript[next_turn:]
        conversation['tool_transcript'] = transcript
        response = {'reply': reply, 'trace': state['trace'], 'sources': state['sources'], '_user_text': state['text']}
        if state.get('voice_context') is not None:
            response['_voice'] = state.get('voice_result', {})
        return {'next_state': saved, 'response': response}

    async def commit(self, state):
        response = await self.workflow.commit(state['token'], state['request_id'], state['next_state'],
            state['response'], bool(state['staged'] or state['cancelled']), state['staged'], state['text'], lease_id=state['lease']['id'])
        return {'response': response}
