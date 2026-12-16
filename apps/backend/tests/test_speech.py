import asyncio
import base64
import io
import wave
import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from homate.application.speech import PreferencesWrite, delivery
from homate.infrastructure.gemini_speech import gemini_audio, SpeechProviderError
from homate.infrastructure.postgres.speech import SpeechPreferences, public_preferences
from homate.presentation import speech
from homate.presentation.dependencies import get_current_user


def wav():
    out = io.BytesIO()
    with wave.open(out, 'wb') as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(24000)
        stream.writeframes(b'\0\0' * 240)
    return out.getvalue()


def test_context_does_not_change_transcript_or_leak_secrets():
    assert delivery('friendly', 'error') != delivery('friendly', 'success')
    assert delivery('friendly', 'error', False) == delivery('friendly', 'success', False)
    assert 'private-test-key' not in repr(PreferencesWrite(api_key='private-test-key'))


def test_encryption_and_public_settings():
    repo = SpeechPreferences('', Fernet.generate_key().decode())
    row = dict(provider='gemini', voice='Kore', style='calm', contextual=True,
               encrypted_key=repo.cipher().encrypt(b'private-test-key').decode())
    assert repo.key(row) == 'private-test-key'
    assert public_preferences(row)['key_configured']
    assert 'private-test-key' not in str(public_preferences(row))
    with pytest.raises(ValueError): SpeechPreferences('', '').cipher()
    with pytest.raises(ValueError): SpeechPreferences('', Fernet.generate_key().decode()).key(row)


def test_gemini_request_separates_style_text_and_key():
    def handle(request):
        import json
        body = json.loads(request.content)
        part = body['input'][0]['content'][0]
        assert part['text'] == 'Đã tắt đèn.'
        assert part['annotations'][0]['style'] == 'calm'
        assert request.headers['x-goog-api-key'] == 'private-test-key'
        assert 'private-test-key' not in request.content.decode()
        return httpx.Response(200, json={'steps': [{'type': 'model_output', 'content': [
            {'type': 'audio', 'data': base64.b64encode(wav()).decode()}]}]})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            assert await gemini_audio(client, 'private-test-key', 'Đã tắt đèn.', 'Kore', 'calm') == wav()
    asyncio.run(run())


@pytest.mark.parametrize('status', [400, 401, 403, 404, 429, 500])
def test_provider_error_never_exposes_body(status):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(status, text='private-test-key'))) as client:
            with pytest.raises(SpeechProviderError) as error:
                await gemini_audio(client, 'private-test-key', 'Xin chào', 'Kore', 'calm')
            assert 'private-test-key' not in str(error.value)
    asyncio.run(run())


def test_settings_require_authentication_and_use_current_home(monkeypatch):
    class Repo:
        def load(self, home_id):
            assert home_id == 'home-a'
            return dict(provider='local', voice='Kore', style='calm', contextual=True, encrypted_key='ciphertext')
    app = FastAPI(); app.include_router(speech.router)
    app.state.household_service = object()
    monkeypatch.setattr(speech, 'repository', lambda _: Repo())
    with TestClient(app) as client:
        assert client.get('/api/dashboard/speech/preferences').status_code in (401, 403)
        app.dependency_overrides[get_current_user] = lambda: {'id': 'account-a', 'home_id': 'home-a', 'role': 'admin'}
        result = client.get('/api/dashboard/speech/preferences')
        assert result.status_code == 200
        assert 'ciphertext' not in result.text
        assert client.put('/api/dashboard/speech/preferences', json={'user_id': 'account-b'}).status_code == 422
        invalid = client.put('/api/dashboard/speech/preferences', json={'api_key': 'private-test-key', 'provider': 'unsupported'})
        assert invalid.status_code == 422 and 'private-test-key' not in invalid.text
        # Scope comes exclusively from authenticated membership, never input.
        assert client.put('/api/dashboard/speech/preferences', json={'home_id': 'home-b'}).status_code == 422
        app.dependency_overrides[get_current_user] = lambda: {'id': 'member-a', 'home_id': 'home-a', 'role': 'member'}
        assert client.get('/api/dashboard/speech/preferences').status_code == 200
        assert client.put('/api/dashboard/speech/preferences', json={'provider': 'local'}).status_code == 403
        assert client.post('/api/dashboard/speech/preview', json={'text': 'Hello'}).status_code == 403


def test_invalid_audio_is_rejected():
    async def run():
        response = {'steps': [{'type': 'model_output', 'content': [{'type': 'audio', 'data': base64.b64encode(b'not audio').decode()}]}]}
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))) as client:
            with pytest.raises(SpeechProviderError):
                await gemini_audio(client, 'test', 'Xin chào', 'Kore', 'calm')
    asyncio.run(run())


def test_database_secret_roundtrip(client, admin, monkeypatch):
    from types import SimpleNamespace
    cipher_key = Fernet.generate_key().decode()
    monkeypatch.setattr(speech, 'get_settings', lambda: SimpleNamespace(speech_credential_key=cipher_key))
    path = '/api/dashboard/speech/preferences'
    result = client.put(path, headers=admin, json={'provider': 'gemini', 'api_key': 'private-test-key'})
    assert result.status_code == 200, result.text
    assert result.json()['key_configured']
    assert 'private-test-key' not in result.text
    repo = SpeechPreferences(client.app.state.database_url, cipher_key)
    from homate.infrastructure.postgres.connection import connect
    with connect(client.app.state.database_url) as conn:
        home_id = conn.execute("SELECT home_id FROM users WHERE id='minh-duc'").fetchone()['home_id']
    saved = repo.load(home_id)
    assert saved['encrypted_key'] != 'private-test-key'
    assert repo.key(saved) == 'private-test-key'
    assert not repo.load('another-home')['encrypted_key']
    login = client.post('/api/dashboard/auth/login', json={'user_id': 'vinh', 'pin': '1234'})
    member = {'Authorization': 'Bearer ' + login.json()['access_token']}
    assert client.get(path, headers=member).json() == result.json()
    assert client.put(path, headers=member, json={'provider': 'local'}).status_code == 403
    assert client.post('/api/dashboard/speech/preview', headers=member, json={'text': 'Hello'}).status_code == 403
    assert client.put(path, headers=admin, json={'provider': 'gemini', 'style': 'calm'}).status_code == 200
    assert repo.key(repo.load(home_id)) == 'private-test-key'
    assert client.put(path, headers=admin, json={'provider': 'local', 'remove_key': True}).status_code == 200
    assert not repo.load(home_id)['encrypted_key']


from test_software import client, admin  # Disposable PostgreSQL fixture; skipped without TEST_DATABASE_URL.


def test_migration_promotes_only_active_admin_preferences(client, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from homate.infrastructure.postgres.connection import connect
    monkeypatch.setenv('DATABASE_URL', client.app.state.database_url)
    config = Config('alembic.ini')
    command.downgrade(config, '0008')
    try:
        with connect(client.app.state.database_url) as conn:
            conn.execute('DELETE FROM speech_preferences')
            conn.execute("""INSERT INTO speech_preferences(user_id,provider,voice,style,encrypted_key,updated_at)
                VALUES ('minh-duc','gemini','Kore','calm','admin-cipher',now()-interval '1 day'),
                       ('vinh','gemini','Puck','friendly','member-cipher',now())""")
        command.upgrade(config, 'head')
        with connect(client.app.state.database_url) as conn:
            rows = conn.execute('SELECT * FROM speech_preferences').fetchall()
            assert len(rows) == 1 and rows[0]['encrypted_key'] == 'admin-cipher'
            assert rows[0]['voice'] == 'Kore'
            conn.execute('DELETE FROM speech_preferences')
    finally:
        command.upgrade(config, 'head')


def test_runtime_shares_home_preferences_and_isolates_other_homes(monkeypatch):
    captured = []
    class Repo:
        def load(self, home_id):
            return dict(provider='gemini', voice='Kore' if home_id == 'home-a' else 'Puck',
                        style='friendly', contextual=True, encrypted_key='encrypted')
        def key(self, row): return 'private-test-key'
    async def synth(client, key, text, voice, style):
        captured.append((voice, text, style))
        assert key == 'private-test-key'
        return wav()
    app = FastAPI(); app.include_router(speech.router); app.state.speech_previews = set()
    monkeypatch.setattr(speech, 'repository', lambda _: Repo())
    monkeypatch.setattr(speech, 'gemini_audio', synth)
    with TestClient(app) as test:
        for user_id, home_id, context in [('a', 'home-a', 'error'), ('b', 'home-a', 'success'), ('c', 'home-b', 'success')]:
            app.dependency_overrides[get_current_user] = lambda: {'id': user_id, 'home_id': home_id, 'role': 'member'}
            response = test.post('/api/dashboard/speech/synthesize', json={'text': 'Thông báo.', 'context': context})
            assert response.status_code == 200 and response.content == wav()
            assert response.headers['x-speech-context'] == context
        assert [item[0] for item in captured] == ['Kore', 'Kore', 'Puck']
        assert 'serious' in captured[0][2] and 'acknowledgement' in captured[1][2]
        assert not app.state.speech_previews


def test_disconnect_cancels_provider_generation(monkeypatch):
    async def run():
        from types import SimpleNamespace
        from homate.application.speech import SynthesisRequest
        started, stopped = asyncio.Event(), asyncio.Event()
        class Repo:
            def load(self, home_id):
                return dict(provider='gemini', voice='Kore', style='friendly', contextual=True)
            def key(self, row): return 'test-key'
        class Request:
            app = SimpleNamespace(state=SimpleNamespace(speech_previews=set()))
            async def receive(self):
                await started.wait()
                return {'type': 'http.disconnect'}
        async def slow(*args):
            started.set()
            try: await asyncio.sleep(30)
            except asyncio.CancelledError:
                stopped.set(); raise
        monkeypatch.setattr(speech, 'repository', lambda _: Repo())
        monkeypatch.setattr(speech, 'gemini_audio', slow)
        request = Request()
        with pytest.raises(speech.HTTPException) as error:
            await asyncio.wait_for(speech.synthesize_for_home(SynthesisRequest(text='Câu cũ'), request, {'id': 'a', 'home_id': 'home-a'}), 2)
        assert error.value.status_code == 499 and stopped.is_set()
        assert not request.app.state.speech_previews
    asyncio.run(run())
