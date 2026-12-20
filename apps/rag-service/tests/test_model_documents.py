from types import SimpleNamespace
from test_rag import database
from homate_rag.indexing.migrate import migrate
from homate_rag.indexing.pgvector import PgVectorIndex
from homate_rag.ingestion.model_documents import ensure_model_document
from homate_rag.storage.files import LocalDocumentStorage


def test_shared_model_vectors_but_isolated_home_documents(database, tmp_path):
    admin_url, runtime_url, role = database
    migrate(admin_url, 'rag-test-password', role)

    class Embeddings:
        calls = 0
        def embed(self, texts):
            self.calls += 1
            return [[1.0] + [0.0] * 383 for _ in texts]

    embeddings = Embeddings()
    index = PgVectorIndex(runtime_url)
    pipeline = SimpleNamespace(index=index, embeddings=embeddings, storage=LocalDocumentStorage(tmp_path))
    model = {'name': 'Public model manual', 'document_version': 'v1',
             'document': '# Model manual\n\nThis model supports dimming. The backend defines supported controls.'}
    first = ensure_model_document(pipeline, {'id': 'a', 'home_id': 'home-a'}, 'light-a', model, lambda: None)
    second = ensure_model_document(pipeline, {'id': 'a', 'home_id': 'home-a'}, 'light-b', model, lambda: None)
    other = ensure_model_document(pipeline, {'id': 'b', 'home_id': 'home-b'}, 'light-c', model, lambda: None)
    assert first['id'] == second['id'] and second['reused']
    assert first['id'] != other['id']
    assert embeddings.calls == 1
    assert index.list('home-a')[0]['device_ids'] == ['light-a', 'light-b']
    assert index.list('home-b')[0]['device_ids'] == ['light-c']
    # A new document revision must not reuse old vectors.
    revised = {**model, 'document_version': 'v2', 'document': model['document'] + '\nNew verified specification.'}
    changed = ensure_model_document(pipeline, {'id': 'a', 'home_id': 'home-a'}, 'light-a', revised, lambda: None)
    assert changed['id'] != first['id'] and embeddings.calls == 2
