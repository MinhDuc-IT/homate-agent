import asyncio
import json
import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from homate.application.llm import PreferencesWrite
from homate.config import Settings
from homate.infrastructure.postgres.llm import LLMPreferences
from homate.presentation import llm
from homate.presentation.dependencies import get_current_user


def test_home_credentials_do_not_fall_back_or_leak():
    settings = Settings(_env_file=None, openai_api_key='environment-key')
    repo = LLMPreferences('', Fernet.generate_key().decode())
    row = dict(source='home', provider='openrouter', model='chosen/model', encrypted_key=None)
    with pytest.raises(ValueError): repo.resolve(row, settings)
    row['encrypted_key'] = repo.secrets.cipher().encrypt(b'private-home-key').decode()
    assert repo.resolve(row, settings) == ('openrouter','chosen/model','private-home-key')
    assert 'private-home-key' not in str(repo.public(row, settings))
    assert 'encrypted_key' not in repo.public(row, settings)
    row['source'] = 'environment'
    assert repo.resolve(row, settings)[2] == 'environment-key'
    assert 'private-home-key' not in repr(PreferencesWrite(api_key='private-home-key'))


@pytest.fixture
def client(monkeypatch):
    class Repo:
        def load(self, home):
            assert home == 'home-a'
            return {'source':'home'}
        def public(self, row, settings): return {'source':'home','key_configured':True}
        def save(self, home, body): assert home == 'home-a'
        def resolve(self, row, settings): return 'openai','selected-model','private-home-key'
    monkeypatch.setattr(llm, 'repository', lambda _: Repo())
    app = FastAPI(); app.include_router(llm.router)
    app.state.household_service = object()
    with TestClient(app) as c:
        yield c


def admin(client):
    client.app.dependency_overrides[get_current_user] = lambda: {'id':'user-a','home_id':'home-a','role':'admin'}


def test_permissions_home_scope_and_secret_validation(client):
    assert client.get('/api/dashboard/llm/preferences').status_code == 401
    admin(client)
    assert client.get('/api/dashboard/llm/preferences').status_code == 200
    result = client.put('/api/dashboard/llm/preferences',json={'provider':'invalid','api_key':'private-key'})
    assert result.status_code == 422 and 'private-key' not in result.text
    assert client.put('/api/dashboard/llm/preferences',json={'home_id':'other'}).status_code == 422
    client.app.dependency_overrides[get_current_user] = lambda: {'id':'member','home_id':'home-a','role':'member'}
    assert client.get('/api/dashboard/llm/preferences').status_code == 200
    assert client.put('/api/dashboard/llm/preferences',json={}).status_code == 403
    assert client.post('/api/dashboard/llm/test').status_code == 403


@pytest.mark.parametrize('stream', [False, True])
def test_proxy_overrides_model_and_preserves_streaming(client, monkeypatch, stream):
    admin(client)
    def handle(request):
        data=json.loads(request.content)
        assert data['model']=='selected-model' and data['store'] is False
        assert request.headers['authorization']=='Bearer private-home-key'
        assert 'private-home-key' not in request.content.decode()
        if stream:
            return httpx.Response(200,text='data: {"choices":[{"index":0,"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
        return httpx.Response(200,json={'choices':[{'message':{'content':'OK'}}]})
    original=httpx.AsyncClient
    monkeypatch.setattr(llm.httpx,'AsyncClient',lambda **kwargs: original(transport=httpx.MockTransport(handle),**kwargs))
    result=client.post('/api/dashboard/llm/chat/completions',json={'messages':[{'role':'user','content':'Hello'}],'model':'attacker-model','stream':stream})
    assert result.status_code==200 and 'OK' in result.text
    assert 'private-home-key' not in result.text
    if stream: assert '[DONE]' in result.text
    assert not llm.active


@pytest.mark.parametrize('status',[401,403,429,500])
def test_provider_failure_does_not_return_body_or_retry(client, monkeypatch, status):
    admin(client); calls=[]
    def handle(request):
        calls.append(request)
        return httpx.Response(status,text='private-home-key confidential provider body')
    original=httpx.AsyncClient
    monkeypatch.setattr(llm.httpx,'AsyncClient',lambda **kwargs: original(transport=httpx.MockTransport(handle),**kwargs))
    result=client.post('/api/dashboard/llm/test')
    assert result.status_code==503 and 'private-home-key' not in result.text
    assert result.headers['X-Provider-Status']==str(status) and len(calls)==1
    assert not llm.active
