"""Shared retrieval input and pre-dispatch evidence checks.

No provider calls, state changes or unscoped document reloads are performed here.
"""
import math

MAX_EVIDENCE = 20
MAX_VECTOR_DIMENSIONS = 4096


def validate_query(question):
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Question must contain 2-1000 characters.')
    return question.strip()


def _finite_number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except (OverflowError, ValueError):
        return False


def validate_search_options(top_k, threshold):
    if type(top_k) is not int or not 1 <= top_k <= 20:
        raise ValueError('RAG_TOP_K must be between 1 and 20.')
    if not _finite_number(threshold) or not -1 <= threshold <= 1:
        raise ValueError('Invalid similarity threshold.')


def validate_vector(vector):
    if (type(vector) not in (list, tuple)
            or not 1 <= len(vector) <= MAX_VECTOR_DIMENSIONS
            or not all(_finite_number(v) for v in vector)
            or not any(vector)):
        raise ValueError('Invalid embedding vector.')
    return list(vector)


def validate_embedding_batch(vectors, count):
    if type(vectors) not in (list, tuple) or len(vectors) != count:
        raise ValueError('Embedding service returned unexpected vector count')
    result = [validate_vector(vector) for vector in vectors]
    if len({len(vector) for vector in result}) > 1:
        raise ValueError('Embedding service returned inconsistent dimensions.')
    return result


def ordered_openai_vectors(data, count):
    if type(data) is not list or len(data) != count:
        raise ValueError('Invalid embedding response index.')
    ordered = {}
    for item in data:
        if type(item) is not dict:
            raise ValueError('Invalid embedding response index.')
        index = item.get('index')
        if type(index) is not int or not 0 <= index < count or index in ordered:
            raise ValueError('Invalid embedding response index.')
        ordered[index] = item['embedding']
    return [ordered[i] for i in range(count)]


def require_embedding_configuration(configuration, *, expected=None, local_only=False):
    if (type(configuration) is not tuple or len(configuration) != 2
            or configuration[0] not in ('ollama', 'openai')
            or not isinstance(configuration[1], str) or not configuration[1].strip()):
        raise ValueError('Invalid embedding configuration.')
    if local_only and configuration[0] != 'ollama':
        raise ValueError('Local embedding configuration required.')
    if expected is not None and configuration != expected:
        raise ValueError('Embedding configuration changed.')
    return configuration


def require_local_embedding(configuration, *, expected=None):
    return require_embedding_configuration(configuration, expected=expected, local_only=True)


def _embedding_config():
    from .embeddings import config
    return config()


def _authorized_queryset(owner, document_ids, provider, model):
    from .document_scope import apply_document_scope
    from .models import KnowledgeChunk
    return apply_document_scope(KnowledgeChunk.objects.all(), owner,
                                document_ids, provider, model).select_related('document')


def reauthorize_passages(passages, owner, document_ids, *, expected, local_only=True):
    """Check full records against current owner-scoped rows; return canonical metadata.

    Explicit scopes are validated again by apply_document_scope. A None scope
    means owner-wide, not unrestricted. Authorization is point-in-time, not
    a transaction spanning the model call. No partial result on failure.
    """
    provider, model = require_embedding_configuration(
        _embedding_config(), expected=expected, local_only=local_only
    )
    if not isinstance(owner, str) or not owner.strip():
        raise ValueError('Document owner is required.')
    if type(passages) is not list or len(passages) > MAX_EVIDENCE:
        raise ValueError('Invalid retrieved evidence.')
    if not passages:
        return []
    scope = tuple(document_ids) if isinstance(document_ids, (list, tuple)) else document_ids
    seen = set()
    result = []
    try:
        base = _authorized_queryset(owner, scope, provider, model)
        for passage in passages:
            if type(passage) is not dict:
                raise ValueError('Invalid evidence record.')
            doc, index = passage.get('document_id'), passage.get('chunk_index')
            text, similarity = passage.get('text'), passage.get('similarity')
            if (type(doc) is not int or doc <= 0 or type(index) is not int or index < 0
                    or (doc, index) in seen or not isinstance(text, str)
                    or not _finite_number(similarity)):
                raise ValueError('Invalid evidence record.')
            seen.add((doc, index))
            chunk = base.get(document_id=doc, index=index)
            if chunk.document_id != doc or chunk.index != index or chunk.text != text:
                raise ValueError('Retrieved evidence changed.')
            result.append(dict(document_id=chunk.document_id, chunk_index=chunk.index,
                               filename=chunk.document.filename, page=chunk.page,
                               text=chunk.text, similarity=similarity))
    except Exception:
        # No model dispatch, unscoped fallback or raw exception disclosure.
        raise ValueError('Unable to reauthorize retrieved evidence.') from None
    return result
