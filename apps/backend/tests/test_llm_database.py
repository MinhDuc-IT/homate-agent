"""Use the disposable-database fixture; never mutate a developer's existing home."""
from cryptography.fernet import Fernet
from test_software import client as database_client
from homate.application.llm import PreferencesWrite
from homate.config import Settings
from homate.infrastructure.postgres.llm import LLMPreferences
from homate.infrastructure.postgres.connection import connect
from homate.presentation import llm
import httpx
import json


def test_keys_persist_per_home_and_provider_changes_do_not_reuse_key(database_client):
    url=database_client.app.state.database_url
    repo=LLMPreferences(url,Fernet.generate_key().decode())
    settings=Settings(_env_file=None,openai_api_key='fallback-test-key')
    first='home-michelin-bois'
    with connect(url) as c:
        c.execute("INSERT INTO homes(id,name,created_at) VALUES ('llm-other-home','Other home',now())")
    repo.save(first,PreferencesWrite(source='home',api_key='private-first-key'))
    original=repo.load(first)
    assert original['encrypted_key']!='private-first-key'
    assert repo.resolve(original,settings)[2]=='private-first-key'
    assert repo.load('llm-other-home')['source']=='environment'
    assert repo.load('llm-other-home')['encrypted_key'] is None
    repo.save(first,PreferencesWrite(source='home',model='another-model'))
    assert repo.load(first)['encrypted_key']==original['encrypted_key']
    repo.save(first,PreferencesWrite(source='home',api_key='rotated-key'))
    assert repo.resolve(repo.load(first),settings)[2]=='rotated-key'
    repo.save(first,PreferencesWrite(source='home',provider='openrouter',model='openai/gpt-4o-mini'))
    assert repo.load(first)['encrypted_key'] is None
    repo.save(first,PreferencesWrite(source='home',provider='openrouter',api_key='router-key'))
    repo.save(first,PreferencesWrite(source='home',provider='openrouter',remove_key=True))
    assert repo.load(first)['encrypted_key'] is None
    assert repo.load(first)['source']=='home'
    repo.save(first,PreferencesWrite(source='environment'))
    assert repo.resolve(repo.load(first),settings)[2]=='fallback-test-key'


def test_api_rotates_key_without_restart_and_never_silently_falls_back(database_client,monkeypatch):
    settings=Settings(_env_file=None,speech_credential_key=Fernet.generate_key().decode(),openai_api_key='default-env-key')
    monkeypatch.setattr(llm,'get_settings',lambda:settings)
    result=database_client.post('/api/dashboard/auth/login',json={'user_id':'minh-duc','pin':'1234'})
    assert result.status_code==200
    headers={'Authorization':'Bearer '+result.json()['access_token']}
    original=httpx.AsyncClient
    calls=[]
    def handle(request):
        calls.append((request.headers['authorization'],json.loads(request.content)['model']))
        if request.headers['authorization']=='Bearer invalid-home-key': return httpx.Response(401,text='sensitive provider body')
        return httpx.Response(200,json={'choices':[{'message':{'content':'OK'}}]})
    monkeypatch.setattr(llm.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs))
    endpoint='/api/dashboard/llm'
    def save(**value):
        response=database_client.put(endpoint+'/preferences',headers=headers,json=value)
        assert response.status_code==200,response.text
        assert 'encrypted_key' not in response.text
        return response.json()
    save(source='home',api_key='first-home-key')
    assert database_client.post(endpoint+'/test',headers=headers).status_code==200
    save(source='home',api_key='second-home-key',model='changed-model')
    assert database_client.post(endpoint+'/test',headers=headers).status_code==200
    assert calls[-2:]==[('Bearer first-home-key','gpt-4o-mini'),('Bearer second-home-key','changed-model')]
    save(source='home',api_key='invalid-home-key')
    count=len(calls)
    response=database_client.post(endpoint+'/test',headers=headers)
    assert response.status_code==503 and 'sensitive provider body' not in response.text
    assert len(calls)==count+1 and calls[-1][0]=='Bearer invalid-home-key'
    save(source='home',remove_key=True)
    count=len(calls)
    assert database_client.post(endpoint+'/test',headers=headers).status_code==503
    assert len(calls)==count
    save(source='environment')
    assert database_client.post(endpoint+'/test',headers=headers).status_code==200
    assert calls[-1][0]=='Bearer default-env-key'
