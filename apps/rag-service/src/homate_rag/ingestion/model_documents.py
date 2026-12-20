"""Reuse trusted model manuals; home documents and links remain isolated."""
from uuid import uuid4
from homate_rag.ingestion.loader import load_text
from homate_rag.ingestion.chunking import split_document
from homate_rag.embedding.model import MODEL, validate_vectors


def ensure_model_document(pipeline, user, device_id, model, authorize):
    content = load_text(model['document'])
    chunks = split_document(content)
    # Filename distinguishes document revisions AND embedding model revisions.
    from hashlib import sha256
    version = sha256((model['document_version'] + ':' + MODEL).encode()).hexdigest()
    filename = 'catalog-' + version + '.md'
    with pipeline.index.model_document_lock(user['home_id'], version):
        existing = next((d for d in pipeline.index.list(user['home_id']) if d['filename'] == filename), None)
        if existing:
            authorize()
            pipeline.index.attach_model_device(user['home_id'], existing['id'], device_id)
            return {'id': existing['id'], 'reused': True, 'document_version': model['document_version']}
        vectors = pipeline.index.model_vectors(chunks, pipeline.embeddings)
        validate_vectors(vectors, len(chunks))
        # The hub might have changed while embedding; recheck before persisting links.
        authorize()
        identifier = str(uuid4())
        key = identifier + '.txt'
        document = dict(id=identifier, home_id=user['home_id'], created_by=user['id'], title=model['name'],
            filename=filename, storage_key=key, model=MODEL, device_ids=[device_id])
        pipeline.storage.write(key, content)
        try: pipeline.index.create(document, chunks, vectors)
        except Exception:
            pipeline.storage.delete(key)
            raise
        return {'id': identifier, 'reused': False, 'document_version': model['document_version']}
