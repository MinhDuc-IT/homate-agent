import asyncio
import json
import httpx
from fastapi import FastAPI, Request, WebSocket
from fastapi.testclient import TestClient
from homate_ai.clients.home_llm import HomeChatModel, ModelIdentityMiddleware, identity
from homate_ai.agent.models import AgentUnavailable
import pytest


def test_parallel_members_do_not_share_model_identity():
    async def run():
        def handle(request):
            token=request.headers['authorization'].split()[1]
            return httpx.Response(200,json={'choices':[{'message':{'content':token}}]})
        async with httpx.AsyncClient(base_url='http://backend/api/dashboard/llm/',transport=httpx.MockTransport(handle)) as client:
            model=HomeChatModel(client)
            async def member(token):
                mark=identity.set(token)
                try:
                    await asyncio.sleep(0)
                    return (await model.complete([{'role':'user','content':'hello'}],[])).text
                finally: identity.reset(mark)
            assert await asyncio.gather(member('session-a'),member('session-b'))==['session-a','session-b']
            with pytest.raises(AgentUnavailable): await model.complete([],[])
    asyncio.run(run())


def test_http_and_voice_identity_are_scoped():
    app=FastAPI(); app.add_middleware(ModelIdentityMiddleware)
    @app.get('/')
    def read(): return {'identity':identity.get()}
    @app.websocket('/ws')
    async def voice(ws:WebSocket):
        await ws.accept()
        for _ in range(2):
            await ws.receive_json(); await ws.send_json({'identity':identity.get()})
        await ws.close()
    with TestClient(app) as client:
        assert client.get('/',headers={'Authorization':'Bearer session-a'}).json()['identity']=='session-a'
        assert client.get('/').json()['identity']==''
        with client.websocket_connect('/ws') as ws:
            ws.send_json({'type':'start','token':'voice-token'})
            assert ws.receive_json()['identity']=='voice-token'
            ws.send_json({'type':'renew_auth','token':'renewed-voice-token'})
            assert ws.receive_json()['identity']=='renewed-voice-token'
        assert client.get('/').json()['identity']==''
