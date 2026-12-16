import io
import wave
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from homate_ai.bootstrap import create_app
from homate_ai.agent.models import BackendError, AgentUnavailable
from homate_ai.speech.session import confirmation_text


class Backend:
    async def identity(self, token):
        if token != 'valid': raise BackendError(401, 'Expired')
        return {'id': 'user'}


class Speech:
    def __init__(self, text='phòng ngủ'): self.text, self.spoken, self.decoded = text, [], []
    async def transcribe(self, token, data, content_type):
        with wave.open(io.BytesIO(data)) as audio:
            assert audio.getframerate() == 16000 and audio.getnchannels() == 1
            self.decoded.append(audio.readframes(audio.getnframes()))
        return self.text
    async def synthesize(self, token, text, **options):
        self.spoken.append(text)
        output = io.BytesIO()
        with wave.open(output, 'wb') as audio:
            audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(16000); audio.writeframes(b'\0\0' * 320)
        return output.getvalue()


class Workflow:
    def __init__(self, plan=None): self.plan, self.decisions = plan, []
    async def conversation(self, token, identifier):
        return {'id': identifier, 'version': 2, 'plan': self.plan}
    async def decide(self, token, identifier, version, approved):
        assert self.plan['id'] == identifier and self.plan['plan_version'] == version
        self.decisions.append((identifier, version, approved))
        self.plan['status'] = 'executed' if approved else 'rejected'
        return self.plan


class Agent:
    def __init__(self, workflow): self.workflow, self.calls = workflow, []
    async def chat(self, *args, voice_context=None):
        self.calls.append((args, voice_context))
        result = {'reply': 'Điều hòa phòng ngủ đang đặt 24 độ.', 'conversation_id': str(uuid4()), 'conversation_version': 2,
                  'pending_actions': [], '_voice': {'expect_reply': True}}
        if self.workflow.plan:
            result['pending_actions'] = [self.workflow.plan]
            if voice_context['pending_plan'] and voice_context['pending_plan']['heard']:
                result['_voice']['decision'] = {'id': self.workflow.plan['id'], 'version': self.workflow.plan['plan_version'], 'approved': True}
        return result
    async def summarize(self, token, identifier): return {'reply': 'Đã mở khóa cửa.'}


def test_explicit_review_replays_backend_plan_even_when_already_heard():
    import asyncio
    from homate_ai.speech.session import VoiceSession
    async def run():
        plan = {'id': str(uuid4()), 'plan_version': 3, 'status': 'pending', 'summary': 'Mở khóa cửa',
                'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
                'steps': [{'summary': 'Cửa chính: Mở khóa', 'review': []}]}
        events = []
        class Socket:
            async def send_json(self, event): events.append(event)
            async def send_bytes(self, data): pass
        class ReviewAgent(Agent):
            async def chat(self, *args, **kwargs):
                return {'reply': 'Untrusted model review', 'conversation_id': args[4],
                    'conversation_version': 2, 'pending_actions': [plan], '_voice': {
                        'review_plan': {'id': plan['id'], 'version': 3}}}
        workflow, speech = Workflow(plan), Speech('đọc lại đi')
        session = VoiceSession(Socket(), speech, ReviewAgent(workflow), workflow, Backend())
        session.token = 'valid'; session.conversation = str(uuid4()); session.heard_plan = (plan['id'], 3)
        await session.run_turn(b'\0\0' * 320)
        assert speech.spoken == [confirmation_text(plan)]
        assert not workflow.decisions
    asyncio.run(run())


def receive_until(socket, kind):
    for _ in range(30):
        result = socket.receive_json()
        if result['type'] == kind: return result
    raise AssertionError('Missing event: ' + kind)


def utterance(socket, identifier=None):
    identifier = identifier or str(uuid4())
    socket.send_json({'type': 'utterance.start', 'turn_id': identifier})
    socket.send_bytes(b'\0\0' * 320)
    socket.send_json({'type': 'utterance.end', 'turn_id': identifier})
    return identifier


def install(client, speech, workflow):
    agent = Agent(workflow)
    client.app.state.speech = speech
    client.app.state.agent = agent
    return agent


def test_audio_turn_and_followup_share_server_conversation_without_click_to_send():
    speech, workflow = Speech(), Workflow()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            assert receive_until(socket, 'transcript')['text'] == 'phòng ngủ'
            result = receive_until(socket, 'reply')
            receive_until(socket, 'audio')
            assert socket.receive_bytes()[:4] == b'RIFF'
            socket.send_json({'type': 'playback.done', 'turn_id': first})
            assert receive_until(socket, 'state')['phase'] == 'listening'
            utterance(socket)
            receive_until(socket, 'reply')
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert agent.calls[1][0][4] == result['conversation_id']
            assert len(speech.decoded) == 2
            socket.send_json({'type': 'close'})


def test_confirmation_is_bound_to_plan_read_aloud_and_runs_after_turn_commit():
    plan = {'id': str(uuid4()), 'plan_version': 7, 'status': 'pending', 'summary': 'Mở khóa cửa',
            'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
            'steps': [{'summary': 'Mở khóa cửa chính'}]}
    workflow, speech = Workflow(plan), Speech('đồng ý')
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        install(client, speech, workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid', 'conversation_id': str(uuid4())})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            assert 'Bạn đồng ý không?' in receive_until(socket, 'reply')['text']
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert not workflow.decisions
            socket.send_json({'type': 'playback.done', 'turn_id': first})
            receive_until(socket, 'state')
            utterance(socket)
            assert receive_until(socket, 'reply')['text'] == 'Đã mở khóa cửa.'
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert workflow.decisions == [(plan['id'], 7, True)]
            socket.send_json({'type': 'close'})


def test_stopped_confirmation_audio_does_not_authorize_yes():
    plan = {'id': str(uuid4()), 'plan_version': 1, 'status': 'pending', 'summary': 'Mở khóa cửa',
            'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(), 'steps': []}
    workflow = Workflow(plan)
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        install(client, Speech('đồng ý'), workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid', 'conversation_id': str(uuid4())})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            receive_until(socket, 'audio'); socket.receive_bytes()
            socket.send_json({'type': 'playback.stop', 'turn_id': first})
            receive_until(socket, 'state')
            utterance(socket)
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert not workflow.decisions
            socket.send_json({'type': 'close'})


@pytest.mark.parametrize('token', ['', 'invalid'])
def test_websocket_requires_live_identity(token):
    with TestClient(create_app(backend=Backend())) as client:
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': token})
            if token: assert socket.receive_json()['type'] == 'error'
            with pytest.raises(WebSocketDisconnect) as error: socket.receive_json()
            assert error.value.code == 4401


def test_short_noise_is_discarded_without_stt_or_agent():
    speech, workflow = Speech(''), Workflow()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            identifier = str(uuid4())
            socket.send_json({'type': 'utterance.start', 'turn_id': identifier})
            socket.send_bytes(b'\0\0' * 320)
            socket.send_json({'type': 'utterance.discard', 'turn_id': identifier})
            receive_until(socket, 'state'); receive_until(socket, 'state')
            assert not speech.decoded and not agent.calls
            socket.send_json({'type': 'close'})


def test_long_confirmation_cannot_be_silently_truncated():
    assert confirmation_text({'summary': 'x' * 5000, 'steps': []}) is None


def test_confirmation_omits_duplicate_headings_but_preserves_repeated_effects_and_shutdowns():
    text = confirmation_text({'summary': 'Thực hiện hai bước',
        'steps': [{'ordinal': 0, 'summary': 'Thiết bị: Bật'}, {'ordinal': 1, 'summary': 'Thiết bị: Bật'}],
        'arguments': {'review': ['1. Thiết bị: Bật', 'Thiết bị: Bật', 'Tắt trước: Thiết bị khác',
                                 '2. Thiết bị: Bật', 'Thiết bị: Bật']}})
    assert text.count('Thiết bị: Bật') == 2
    assert 'Tắt trước: Thiết bị khác' in text


def test_segmented_audio_can_be_interrupted_before_remaining_tts_finishes():
    import asyncio
    class SlowSpeech(Speech):
        async def synthesize(self, token, text, **options):
            if text == 'Bạn muốn hỏi gì thêm?': await asyncio.sleep(30)
            return await super().synthesize(token, text)
    class LongAgent(Agent):
        async def chat(self, *args, **kwargs):
            result = await super().chat(*args, **kwargs)
            result['reply'] = 'Điều hòa đang đặt 24 độ. Bạn muốn hỏi gì thêm?'
            return result
    workflow, speech = Workflow(), SlowSpeech()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        client.app.state.speech = speech; client.app.state.agent = LongAgent(workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid', 'audio_mode': 'segments'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            part = receive_until(socket, 'audio')
            assert part['sequence'] == 0 and part['last'] is False
            socket.receive_bytes()
            second = str(uuid4())
            socket.send_json({'type': 'utterance.start', 'turn_id': second, 'interrupted_turn_id': first})
            assert receive_until(socket, 'state')['phase'] == 'recording'
            socket.send_json({'type': 'close'})


def test_slow_agent_gets_one_courtesy_message_without_changing_result(monkeypatch):
    import asyncio
    monkeypatch.setattr('homate_ai.speech.session.PROGRESS_DELAY', .01)
    class SlowAgent(Agent):
        async def chat(self, *args, **kwargs):
            await asyncio.sleep(.15)
            return await super().chat(*args, **kwargs)
    workflow, speech = Workflow(), Speech()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        client.app.state.speech = speech; client.app.state.agent = SlowAgent(workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid', 'audio_mode': 'segments'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            utterance(socket)
            assert receive_until(socket, 'progress')['text'] == 'Chờ chút nhé.'
            assert receive_until(socket, 'audio')['kind'] == 'progress'
            socket.receive_bytes()
            assert '24 độ' in receive_until(socket, 'reply')['text']
            assert receive_until(socket, 'audio')['kind'] == 'reply'
            socket.receive_bytes()
            assert speech.spoken.count('Chờ chút nhé.') == 1
            socket.send_json({'type': 'close'})


def test_segmented_confirmation_requires_completion_of_final_segment():
    plan = {'id': str(uuid4()), 'plan_version': 7, 'status': 'pending', 'summary': 'Mở khóa cửa',
            'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
            'steps': [{'summary': 'Mở khóa cửa chính'}]}
    workflow, speech = Workflow(plan), Speech('đồng ý')
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid', 'audio_mode': 'segments', 'conversation_id': str(uuid4())})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            part = receive_until(socket, 'audio'); socket.receive_bytes()
            assert part['last'] is False
            socket.send_json({'type': 'playback.done', 'turn_id': first, 'sequence': part['sequence']})
            while not part['last']:
                part = receive_until(socket, 'audio'); socket.receive_bytes()
            assert not workflow.decisions
            socket.send_json({'type': 'playback.done', 'turn_id': first, 'sequence': part['sequence']})
            assert receive_until(socket, 'state')['phase'] == 'listening'
            utterance(socket)
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert agent.calls[1][1]['pending_plan']['heard'] is True
            assert len(workflow.decisions) == 1
            socket.send_json({'type': 'close'})


def test_barge_in_retains_context_but_does_not_confirm_unfinished_plan():
    plan = {'id': str(uuid4()), 'plan_version': 7, 'status': 'pending', 'summary': 'Mở khóa cửa',
            'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
            'steps': [{'summary': 'Mở khóa cửa chính'}]}
    workflow, speech = Workflow(plan), Speech('đồng ý')
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid', 'conversation_id': str(uuid4())})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            receive_until(socket, 'audio'); socket.receive_bytes()
            second = str(uuid4())
            socket.send_json({'type': 'utterance.start', 'turn_id': second, 'interrupted_turn_id': first})
            assert receive_until(socket, 'state')['phase'] == 'recording'
            # A delayed completion from interrupted playback must not mark consent as heard.
            socket.send_json({'type': 'playback.done', 'turn_id': first})
            socket.send_bytes(b'\0\0' * 320)
            socket.send_json({'type': 'utterance.end', 'turn_id': second})
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert len(agent.calls) == 2
            assert agent.calls[1][1]['pending_plan']['heard'] is False
            assert not workflow.decisions
            socket.send_json({'type': 'close'})


def test_waiting_for_answer_reminds_once_then_closes_without_replaying_request(monkeypatch):
    monkeypatch.setattr('homate_ai.speech.session.ANSWER_SECONDS', .1)
    workflow, speech = Workflow(), Speech()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            receive_until(socket, 'audio'); socket.receive_bytes()
            socket.send_json({'type': 'playback.done', 'turn_id': first})
            assert 'vẫn đang nghe' in receive_until(socket, 'reply')['text']
            receive_until(socket, 'audio'); socket.receive_bytes()
            socket.send_json({'type': 'playback.done', 'turn_id': first})
            assert receive_until(socket, 'closed')['reason'] == 'idle'
            assert len(agent.calls) == 1
            assert len(speech.spoken) == 2


def test_spoken_end_session_closes_after_goodbye_audio():
    class ClosingAgent(Agent):
        async def chat(self, *args, **kwargs):
            result = await super().chat(*args, **kwargs)
            result['_voice'] = {'close_session': True}
            return result
    workflow, speech = Workflow(), Speech('thôi, dừng nhé')
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        client.app.state.speech = speech
        client.app.state.agent = ClosingAgent(workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            first = utterance(socket)
            receive_until(socket, 'audio'); socket.receive_bytes()
            socket.send_json({'type': 'playback.done', 'turn_id': first})
            assert receive_until(socket, 'closed')['reason'] == 'completed'


def test_oversized_or_out_of_turn_audio_is_rejected():
    with TestClient(create_app(backend=Backend())) as client:
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            socket.send_bytes(b'\0\0')
            with pytest.raises(WebSocketDisconnect) as error: socket.receive_json()
            assert error.value.code == 4400


def test_long_utterance_is_discarded_and_asks_to_shorten_without_agent_execution():
    speech, workflow = Speech(), Workflow()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            identifier = str(uuid4())
            socket.send_json({'type': 'utterance.start', 'turn_id': identifier})
            socket.send_bytes(b'\0\0' * 320)
            socket.send_json({'type': 'utterance.discard', 'turn_id': identifier, 'reason': 'too_long'})
            assert 'nói ngắn hơn' in receive_until(socket, 'reply')['text']
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert not speech.decoded and not agent.calls
            socket.send_json({'type': 'close'})


def test_tts_failure_preserves_reply_and_reopens_listening():
    class FailingSpeech(Speech):
        async def synthesize(self, token, text, **options): raise AgentUnavailable('TTS unavailable')
    with TestClient(create_app(backend=Backend(), workflow=Workflow())) as client:
        install(client, FailingSpeech(), client.app.state.workflow)
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid'})
            receive_until(socket, 'ready'); receive_until(socket, 'state')
            utterance(socket)
            assert receive_until(socket, 'reply')['text']
            assert receive_until(socket, 'error')['stage'] == 'tts'
            assert receive_until(socket, 'state')['phase'] == 'listening'
            socket.send_json({'type': 'close'})
