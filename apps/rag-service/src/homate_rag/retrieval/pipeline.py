"""Question -> query embedding -> vector search -> source context."""
from homate_rag.embedding.model import validate_vectors
from homate_rag.retrieval.context import build_context
from homate_rag.retrieval.ranking import rank_candidates


class RetrievalPipeline:
    def __init__(self, index, embeddings, devices):
        self.index, self.embeddings, self.devices = index, embeddings, devices

    def run(self, home_id, query, device_id=None, limit=5):
        if device_id: self.devices.validate([device_id])
        vectors = self.embeddings.embed([query])
        validate_vectors(vectors, 1)
        candidate_limit = max(40, limit * 4)
        dense = self.index.search(home_id, vectors[0], device_id, candidate_limit, 0.35)
        lexical = self.index.search_text(home_id, query, device_id, candidate_limit)
        return build_context(rank_candidates(query, dense, lexical, limit))

