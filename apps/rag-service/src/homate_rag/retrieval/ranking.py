"""Fuse dense retrieval with lexical evidence, without product-specific rules."""
from collections import Counter
import math
import re


def tokens(text):
    text = re.sub(r'https?://\S+', ' ', text)
    return re.findall(r'\w+', text.lower(), flags=re.UNICODE)


def rank_candidates(query, dense, lexical, limit):
    candidates = {row['chunk_id']: dict(row) for row in [*lexical, *dense]}
    if not candidates: return []
    counts = {key: Counter(tokens(row['content'])) for key, row in candidates.items()}
    average = sum(sum(c.values()) for c in counts.values()) / len(counts) or 1
    terms = set(tokens(query))
    df = {word: sum(word in c for c in counts.values()) for word in terms}
    def bm25(identifier):
        count = counts[identifier]; length = sum(count.values())
        return sum(math.log(1 + (len(counts) - df[word] + .5) / (df[word] + .5))
                   * count[word] * 2.2 / (count[word] + 1.2 * (.25 + .75 * length / average))
                   for word in terms if count[word])
    lexical_order = sorted((key for key in candidates if bm25(key) > 0),
                           key=lambda key: (-bm25(key), key))
    lexical_ranks = {key: rank for rank, key in enumerate(lexical_order, 1)}
    dense_ranks = {row['chunk_id']: rank for rank, row in enumerate(dense, 1)}
    ranked = []
    for key, row in candidates.items():
        score = sum(1 / (60 + ranks[key]) for ranks in (dense_ranks, lexical_ranks) if key in ranks)
        # Structural headings and source-link paragraphs have little answer
        # content. Keep them available, but avoid treating identity as an answer.
        content = row['content'].strip()
        if content.startswith('#') or (re.search(r'https?://', content) and len(tokens(content)) <= 16): score *= .5
        row.update(retrieval_score=score, retrieval_method='hybrid_bm25_rrf')
        # Keep vector similarity separate; lexical-only candidates have no cosine.
        row.setdefault('score', None)
        ranked.append(row)
    return sorted(ranked, key=lambda row: (-row['retrieval_score'], row['chunk_id']))[:limit]
