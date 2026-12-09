"""Runs inside rag-service: real encoder, production chunker/search, TEMP tables.

Input/output JSON over stdin/stdout. No application table or document is modified.
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid5, NAMESPACE_URL

from psycopg.types.json import Jsonb
from homate_rag.embedding.encoder import LocalEmbeddings
from homate_rag.embedding.model import MODEL, DIMENSIONS
from homate_rag.ingestion.chunking import split_document
from homate_rag.indexing.connection import connect
import homate_rag.indexing.pgvector as repository
import homate_rag.retrieval.pipeline as retrieval_module
import homate_rag.retrieval.ranking as ranking_module
from homate_rag.retrieval.pipeline import RetrievalPipeline


def run(payload):
    embeddings=LocalEmbeddings(os.environ.get('MODEL_CACHE','/models'))
    corpus=[]; documents=[]
    for document in payload['documents']:
        digest=hashlib.sha256(document['content'].encode()).hexdigest()
        identifier=str(uuid5(NAMESPACE_URL,document['filename']+digest))
        documents.append({**document,'id':identifier,'sha256':digest})
        for ordinal,chunk in enumerate(split_document(document['content'])):
            corpus.append({**chunk,'document_id':identifier,'filename':document['filename'],
                'ordinal':ordinal,'chunk_id':str(uuid5(NAMESPACE_URL,identifier+':'+str(ordinal)))})
    vectors=embeddings.embed([c['content'] for c in corpus])
    connection=connect(os.environ['RAG_DATABASE_URL'])
    original=repository.connect
    try:
        connection.execute('CREATE TEMP TABLE documents(id UUID PRIMARY KEY, home_id TEXT, title TEXT, filename TEXT, model TEXT) ON COMMIT DROP')
        connection.execute(f'CREATE TEMP TABLE chunks(id UUID PRIMARY KEY, document_id UUID, ordinal INTEGER, content TEXT, metadata JSONB, embedding public.vector({DIMENSIONS})) ON COMMIT DROP')
        connection.execute('CREATE TEMP TABLE document_devices(document_id UUID, device_id TEXT) ON COMMIT DROP')
        connection.executemany('INSERT INTO pg_temp.documents VALUES(%s,%s,%s,%s,%s)',
            [(d['id'],'benchmark-rag',d['filename'],d['filename'],MODEL) for d in documents])
        connection.executemany('INSERT INTO pg_temp.document_devices VALUES(%s,%s)',
            [(d['id'],d['filename']) for d in documents])
        connection.executemany('INSERT INTO pg_temp.chunks VALUES(%s,%s,%s,%s,%s,%s::public.vector)',
            [(c['chunk_id'],c['document_id'],c['ordinal'],c['content'],Jsonb(c['metadata']),json.dumps(v)) for c,v in zip(corpus,vectors,strict=True)])
        @contextmanager
        def temporary_connection(_url): yield connection
        repository.connect=temporary_connection
        class Directory:
            def validate(self, identifiers):
                if set(identifiers)-{d['filename'] for d in documents}: raise ValueError('Unknown benchmark profile')
        pipeline=RetrievalPipeline(repository.PgVectorIndex('temporary-connection'),embeddings,Directory())
        rows=[]
        for query in payload['queries']:
            # Relevance is defined before retrieval, over the entire frozen corpus.
            relevant=[c['chunk_id'] for c in corpus if c['filename']==query['filename']
                      and any(quote in c['content'] for quote in query['evidence_any'])]
            if not relevant: raise ValueError('Gold evidence missing from corpus: '+query['id'])
            started=time.perf_counter()
            row={**query,'relevant_chunk_ids':relevant}
            try:
                row['chunks']=pipeline.run('benchmark-rag',query['query'],
                    query['filename'] if query.get('filtered') else None,payload['k'])
            except Exception as error:
                row.update(error=type(error).__name__,chunks=[])
            row['latency_ms']=round((time.perf_counter()-started)*1000,2)
            rows.append(row)
        source_hash=hashlib.sha256(b''.join(Path(module.__file__).read_bytes()
            for module in (repository,retrieval_module,ranking_module))).hexdigest()
        return {'scope':'isolated-production-RAG; temporary PostgreSQL tables, dense + lexical candidates, BM25/RRF ranking, real local embedding',
            'retrieval_source_sha256':source_hash,
            'model':MODEL,'dimensions':DIMENSIONS,'threshold':0.35,'chunk_count':len(corpus),
            'corpus':[{'filename':d['filename'],'sha256':d['sha256']} for d in documents],
            'indexing_vectors_measured':True,'query_model_warm':True,'k':payload['k'],'results':rows}
    finally:
        repository.connect=original
        connection.rollback()
        connection.close()


if __name__=='__main__':
    print(json.dumps(run(json.load(sys.stdin)),ensure_ascii=False))
