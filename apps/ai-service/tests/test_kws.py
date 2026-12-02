from fastapi.testclient import TestClient
from homate_ai.bootstrap import create_app
from homate_ai.speech.wake import WAKE_HEADER
from test_voice_session import Backend, Speech, Workflow, install, receive_until, utterance


class Kws:
    def __init__(self): self.received, self.closed, self.epochs = [], False, 0
    async def open(self): pass
    async def reset(self): self.epochs += 1
    async def close(self): self.closed = True
    async def push(self, raw):
        self.received.append(raw)
        return {'detected': len(self.received) == 2, 'keyword': 'Friday', 'end_sample': 2000}


def packet(epoch=1): return WAKE_HEADER + epoch.to_bytes(4, 'little') + b'\0\0' * 1600


def start(socket):
    socket.send_json({'type': 'start', 'token': 'valid', 'wake_word': True})
    assert receive_until(socket, 'ready')['wake_phrase'] == 'Friday'
    state = receive_until(socket, 'state')
    assert state['phase'] == 'standby'
    return state['wake_epoch']


def test_streaming_wake_never_calls_stt_or_agent_and_preserves_command_path():
    speech, workflow, kws = Speech('bật đèn'), Workflow(), Kws()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow)
        client.app.state.kws_factory = lambda: kws
        with client.websocket_connect('/api/ai/voice/session') as socket:
            epoch = start(socket)
            socket.send_bytes(packet(epoch))
            assert receive_until(socket, 'wake_ack')['samples'] == 1600
            assert not agent.calls and not speech.decoded
            socket.send_bytes(packet(epoch))
            awakened = receive_until(socket, 'awakened')
            assert awakened['end_sample'] == 2000
            assert receive_until(socket, 'state')['phase'] == 'listening'
            # Frames sent before the browser received the wake event must not
            # be mistaken for command PCM or terminate the active connection.
            socket.send_bytes(packet(epoch))
            utterance(socket)
            assert receive_until(socket, 'transcript')['text'] == 'bật đèn'
            receive_until(socket, 'audio'); socket.receive_bytes()
            assert len(agent.calls) == len(speech.decoded) == 1
            assert len(kws.received) == 2
            socket.send_json({'type': 'close'})
    assert kws.closed


def test_standby_cannot_bypass_gate_by_sending_command_events():
    speech, workflow, kws = Speech(), Workflow(), Kws()
    with TestClient(create_app(backend=Backend(), workflow=workflow)) as client:
        agent = install(client, speech, workflow); client.app.state.kws_factory = lambda: kws
        with client.websocket_connect('/api/ai/voice/session') as socket:
            epoch = start(socket)
            from uuid import uuid4
            socket.send_json({'type': 'utterance.start', 'turn_id': str(uuid4())})
            assert receive_until(socket, 'error')['stage'] == 'busy'
            socket.send_bytes(packet(epoch - 1))
            socket.send_bytes(packet(epoch))
            receive_until(socket, 'wake_ack')
            assert len(kws.received) == 1 and not agent.calls and not speech.decoded
            socket.send_json({'type': 'close'})


def test_unavailable_kws_is_explicit_error_not_stt_fallback():
    from homate_ai.agent.models import AgentUnavailable
    class Failed(Kws):
        async def open(self): raise AgentUnavailable('KWS unavailable')
    with TestClient(create_app(backend=Backend(), workflow=Workflow())) as client:
        agent = install(client, Speech(), Workflow()); client.app.state.kws_factory = Failed
        with client.websocket_connect('/api/ai/voice/session') as socket:
            socket.send_json({'type': 'start', 'token': 'valid', 'wake_word': True})
            assert receive_until(socket, 'error')['stage'] == 'service'
            assert not agent.calls


def test_wake_auth_renewal_cannot_switch_account():
    class IdentityBackend(Backend):
        async def identity(self, token):
            return {'id': 'other' if token == 'other' else 'user', 'home_id': 'home'}
    with TestClient(create_app(backend=IdentityBackend(), workflow=Workflow())) as client:
        client.app.state.kws_factory = Kws
        with client.websocket_connect('/api/ai/voice/session') as socket:
            start(socket)
            socket.send_json({'type': 'renew_auth', 'token': 'other'})
            assert socket.receive()['code'] == 4403
