"""Combined meaning and keyword search for standard document answers."""
from pgvector.django import CosineDistance

from .hybrid import retrieve_candidates
from .ml_search import _index
from .models import KnowledgeChunk
from .rank_fusion import fuse_candidates

CANDIDATES = 20


def _keywords(base, question, limit):
    index = _index(base)
    # None keeps PostgreSQL keyword search, which very large libraries need.
    return index.search(question, limit) if index else None


def search(question, owner_sub, *, embedder, top_k, min_similarity):
    """Return the best passages for one owner, each with its real similarity.

    Embedding search alone tends to miss exact names. Every passage must still
    reach min_similarity, so a shared word is not enough on its own.
    """
    vectors = []

    def embed_question(_):
        # The candidate search accepts 1,000 characters; the embedding covers the whole question.
        vectors.extend(embedder([question]))
        return vectors

    pool = retrieve_candidates(question.strip()[:1000], owner_sub, candidate_limit=max(CANDIDATES, top_k),
                               min_similarity=min_similarity, embedder=embed_question, lexical=_keywords)
    ranked = fuse_candidates(pool, top_k=120)
    missing = [row['chunk_id'] for row in ranked if row['similarity'] is None]
    found = dict(KnowledgeChunk.objects.filter(pk__in=missing)
                 .annotate(distance=CosineDistance('embedding', vectors[0]))
                 .values_list('pk', 'distance')) if missing else {}
    passages = []
    for row in ranked:
        similarity = row['similarity']
        if similarity is None:
            similarity = 1 - float(found.get(row['chunk_id'], 2))
        if similarity >= min_similarity:
            passages.append({**{k: row[k] for k in ('document_id', 'filename', 'page', 'chunk_index', 'text')},
                             'similarity': round(similarity, 4)})
    return passages[:top_k]
