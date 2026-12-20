"""Installation -> durable job -> authenticated RAG -> reusable model document."""
import asyncio
import json
from pathlib import Path
import httpx
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy.engine import URL
from test_rag import database
from homate.software_bootstrap import create_app as backend_app
from homate.knowledge_worker import knowledge_worker
from homate_rag.app import create_app as rag_app
from homate_rag.config import Settings
from homate_rag.clients.backend import BackendAccess
from homate_rag.indexing.migrate import migrate
from homate_rag.storage.files import LocalDocumentStorage


def test_installations_enqueue_and_reuse_manual_without_blocking_control(database, tmp_path, monkeypatch):
    admin_url, runtime_url, role = database
    params = conninfo_to_dict(admin_url)
    backend_url = URL.create('postgresql+psycopg', username=params.get('user'), password=params.get('password'),
        host=params.get('host'), port=int(params.get('port', 5432)), database=params['dbname']).render_as_string(hide_password=False)
    backend_dir = Path(__file__).resolve().parents[2] / 'backend'
    config = Config(str(backend_dir / 'alembic.ini'))
    config.set_main_option('script_location', str(backend_dir / 'migrations'))
    monkeypatch.setenv('DATABASE_URL', backend_url)
    command.upgrade(config, 'head')
    migrate(admin_url, 'rag-test-password', role)

    class Embeddings:
        calls = 0
        def embed(self, texts):
            self.calls += 1
            return [[1.0] + [0.0] * 383 for _ in texts]

    embeddings = Embeddings()
    with TestClient(backend_app(backend_url, start_workers=False)) as backend:
        def backend_request(request):
            response = backend.request(request.method, request.url.path, content=request.content,
                headers={'Authorization': request.headers['authorization'], 'Content-Type': 'application/json'})
            return httpx.Response(response.status_code, json=response.json())
        login = backend.post('/api/dashboard/auth/login', json={'user_id': 'minh-duc', 'pin': '1234'})
        headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
        models = backend.get('/api/dashboard/inventory/models', headers=headers).json()
        model = next(m for m in models if m['kind'] == 'bulb')
        identifiers = []
        for name in ('Lamp A', 'Lamp B'):
            response = backend.post('/api/dashboard/inventory/devices', headers=headers,
                json={'model_id': model['id'], 'name': name, 'room_id': 'living'})
            assert response.status_code == 201, response.text
            identifiers.append(response.json()['id'])
        # A pending manual does not prevent executing an ordinary device action.
        assert backend.post(f'/api/dashboard/devices/{identifiers[0]}/actions', headers=headers,
            json={'key': 'power', 'value': True}).status_code == 200
        with httpx.Client(base_url='http://backend', transport=httpx.MockTransport(backend_request)) as transport:
            app = rag_app(Settings(rag_database_url=runtime_url), backend=BackendAccess(transport),
                embeddings=embeddings, storage=LocalDocumentStorage(tmp_path))
            with TestClient(app) as rag:
                def rag_request(request):
                    response = rag.post(request.url.path, headers={'Authorization': request.headers['authorization']},
                        json=json.loads(request.content))
                    return httpx.Response(response.status_code, json=response.json())
                original = httpx.AsyncClient
                monkeypatch.setattr('homate.knowledge_worker.httpx.AsyncClient',
                    lambda **kwargs: original(transport=httpx.MockTransport(rag_request), **kwargs))
                runtime = backend.app.state.hub_runtime
                async def run():
                    task = asyncio.create_task(knowledge_worker(runtime))
                    try:
                        async with asyncio.timeout(30):
                            while True:
                                rows = backend.app.state.inventory.installed(runtime.home_id)
                                if all(next(r for r in rows if r['id'] == identifier)['knowledge_status'] == 'ready' for identifier in identifiers): break
                                await asyncio.sleep(0.1)
                    finally:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                asyncio.run(run())
                documents = rag.get('/api/rag/documents', headers=headers).json()['documents']
                assert len(documents) == 1 and set(documents[0]['device_ids']) == set(identifiers)
                assert embeddings.calls == 1
