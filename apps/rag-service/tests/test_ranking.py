from homate_rag.retrieval.ranking import rank_candidates
from homate_rag.retrieval.pipeline import RetrievalPipeline


def row(key, content, score=.8):
    return {'chunk_id': key, 'document_id': 'document', 'content': content,
            'score': score, 'metadata': {}, 'title': 'Guide'}


def test_answer_evidence_beats_repeated_product_identity_and_links():
    source = row('source', 'Official source for Example Cooler Z9: https://example.com/specs')
    heading = row('heading', '# Example Cooler Z9')
    answer = row('answer', 'Example Cooler Z9 rated power is 17 W.')
    ranked = rank_candidates('Example Cooler Z9 rated power?', [source, heading], [source, heading, answer], 2)
    assert ranked[0]['chunk_id'] == 'answer'
    assert len({r['chunk_id'] for r in ranked}) == len(ranked)


def test_semantic_candidate_survives_when_query_uses_different_words():
    answer = row('answer', 'Consumes seventeen watts in normal operation.')
    assert rank_candidates('electricity requirement', [answer], [], 5)[0]['chunk_id'] == 'answer'
    assert rank_candidates('anything', [], [], 5) == []


def test_hybrid_uses_same_home_and_device_filter_for_both_candidate_sources():
    calls = []
    class Index:
        def search(self, home, vector, device, limit, threshold):
            calls.append(('dense', home, device, limit)); return []
        def search_text(self, home, query, device, limit):
            calls.append(('text', home, device, limit)); return [row('answer', 'Power 17 W')]
    class Embeddings:
        def embed(self, texts): return [[1.] + [0.] * 383]
    class Devices:
        def validate(self, identifiers): assert identifiers == ['scoped-device']
    result = RetrievalPipeline(Index(), Embeddings(), Devices()).run('scoped-home', 'power', 'scoped-device')
    assert result[0]['chunk_id'] == 'answer'
    assert all(call[1:3] == ('scoped-home', 'scoped-device') for call in calls)
