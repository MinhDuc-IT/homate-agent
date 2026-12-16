import asyncio
import json
import httpx
import pytest
from homate_ai.speech.client import HomeSpeechSynthesizer
from homate_ai.speech.service import SpeechService
from homate_ai.agent.models import AgentUnavailable, BackendError
from homate_ai.speech.session import VoiceSession, response_context
from test_speech import wav_bytes, Backend, Speech


def test_home_adapter_forwards_context_and_identity_without_keys():
    async def run():
        seen = []
        def handler(request):
            seen.append(request)
            assert request.headers['authorization'] == 'Bearer valid'
            if request.method == 'GET': return httpx.Response(200, json={'provider': 'gemini'})
            assert request.url.path == '/api/dashboard/speech/synthesize'
            assert json.loads(request.content) == {'text': 'Bạn chọn phòng nào?', 'context': 'clarification'}
            return httpx.Response(200, content=wav_bytes())
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = HomeSpeechSynthesizer(client, 'http://backend')
            service = SpeechService(Backend(), Speech(), adapter)
            assert not await service.can_prepare('valid')
            assert await service.synthesize('valid', 'Bạn chọn phòng nào?', context='clarification') == wav_bytes()
            assert len(seen) == 2
            with pytest.raises(BackendError):
                await service.synthesize('invalid', 'Xin chào')
            assert len(seen) == 2
    asyncio.run(run())


@pytest.mark.parametrize('code', [400, 429, 502])
def test_cloud_error_does_not_retry_or_leak_response(code):
    async def run():
        calls = []
        def handler(request):
            calls.append(request)
            return httpx.Response(code, text='private-provider-response')
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(AgentUnavailable) as error:
                await HomeSpeechSynthesizer(client, 'http://backend').synthesize('hello', token='valid')
            assert 'private-provider-response' not in str(error.value)
            assert len(calls) == 1
    asyncio.run(run())


def test_slow_provider_is_cancelled_without_audio_after_barge_in():
    async def run():
        started, cancelled = asyncio.Event(), asyncio.Event()
        async def handler(request):
            started.set()
            try: await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled.set(); raise
            return httpx.Response(200, content=wav_bytes())
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            service = SpeechService(Backend(), Speech(), HomeSpeechSynthesizer(client, 'http://backend'))
            session = VoiceSession(None, service, None, None, None)
            session.token = 'valid'
            task = asyncio.create_task(session.synthesize_chunk('Câu cũ', 'error'))
            await asyncio.wait_for(started.wait(), 1)
            session.stop_audio.set()
            assert await asyncio.wait_for(task, 1) is None
            assert cancelled.is_set()
    asyncio.run(run())


def test_delivery_uses_outcomes_not_words():
    assert response_context({'reply': 'Đã bật đèn'}) == 'neutral'
    assert response_context({'pending_actions': [{'status': 'executed'}]}) == 'success'
    assert response_context({'pending_actions': [{'status': 'executed'}, {'status': 'failed'}]}) == 'error'
    assert response_context({'pending_actions': [{'status': 'pending'}]}) == 'confirmation'
    assert response_context({'_voice': {'purpose': 'clarification'}}) == 'clarification'


def test_aura_passes_same_context_to_all_audio_segments():
    async def run():
        calls = []
        class Voice:
            async def synthesize(self, token, text, *, context='neutral'):
                calls.append((text, context)); return wav_bytes()
        class Socket:
            async def send_json(self, event): pass
            async def send_bytes(self, data): pass
        session = VoiceSession(Socket(), Voice(), None, None, None)
        session.segmented = True
        await session.say('Thiết bị đang mất kết nối. Bạn kiểm tra nguồn nhé.', context='error')
        assert calls and all(context == 'error' for _, context in calls)
    asyncio.run(run())
