"""Extractive compression of authorized passages; never fabricate source text."""
import re
from copy import deepcopy


def _terms(text):
    return set(re.findall(r'[^\W_]+', text.casefold()))


def compress_passages(question, passages, *, max_chars=12000, per_passage=2000):
    """Select complete source sentences with neighboring context, retaining offsets.

    Budget counts the returned context string, including separators. Oversized
    sentences are omitted rather than cut mid-fact. Evidence stays unchanged.
    """
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Invalid question.')
    if (type(max_chars) is not int or not 1 <= max_chars <= 12000
            or type(per_passage) is not int or not 1 <= per_passage <= 12000):
        raise ValueError('Invalid compression budget.')
    if not isinstance(passages, (list, tuple)) or len(passages) > 120:
        raise ValueError('Invalid passages.')
    seen = set()
    for row in passages:
        if (not isinstance(row, dict) or type(row.get('chunk_id')) is not int
                or row['chunk_id'] in seen or not isinstance(row.get('text'), str)
                or len(row['text']) > 100000):
            raise ValueError('Invalid compression evidence.')
        seen.add(row['chunk_id'])
    terms = _terms(question)
    selected, blocks = [], []
    used = 0
    for row in passages:
        text = row['text']
        # Split only at whitespace after punctuation or at paragraph boundaries.
        spans = []
        start = 0
        for match in re.finditer(r'(?<=[.!?])\s+|\n\s*\n', text):
            if text[start:match.start()].strip():
                spans.append((start, match.start()))
            start = match.end()
        if text[start:].strip():
            spans.append((start, len(text)))
        scores = [len(terms & _terms(text[a:b])) for a, b in spans]
        ranked = sorted(range(len(spans)), key=lambda i: (-scores[i], i))
        chosen = set()
        remaining = min(per_passage, max_chars - used - (2 if blocks else 0))
        for i in ranked:
            if not scores[i]:
                continue
            # Include neighbors as a unit to retain qualifiers and antecedents.
            group = chosen | set(range(max(0, i-1), min(len(spans), i+2)))
            size = sum(spans[j][1]-spans[j][0] for j in group) + max(0, len(group)-1)
            if size <= remaining:
                chosen = group
        # No lexical overlap: preserve full passage if it fits, not an arbitrary excerpt.
        if not chosen and text.strip() and len(text) <= remaining:
            offsets = [(0, len(text))]
        else:
            offsets = [spans[i] for i in sorted(chosen)]
        if not offsets:
            continue
        excerpt = '\n'.join(text[a:b] for a,b in offsets)
        used += len(excerpt) + (2 if blocks else 0)
        blocks.append(excerpt)
        selected.append(dict(deepcopy(row), compressed_text=excerpt,
                             source_spans=[{'start': a, 'end': b} for a,b in offsets]))
    original = sum(len(row['text']) for row in passages)
    context = '\n\n'.join(blocks)
    return {'passages': selected, 'original_passages': deepcopy(list(passages)),
            'context': context, 'original_chars': original, 'context_chars': len(context),
            'retained_fraction': sum(len(r['compressed_text']) for r in selected)/original if original else 0.0,
            'omitted_count': len(passages)-len(selected), 'compressor': 'extractive-v1'}


def retrieve_compressed(question, owner_sub, *, max_chars=12000, per_passage=2000, **retrieval_options):
    """Opt-in wrapper around existing owner-scoped multi-query retrieval."""
    from .multi_query import retrieve_multi_query
    from .retrieval import RetrievalError
    try:
        compress_passages(question, [], max_chars=max_chars, per_passage=per_passage)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    result = retrieve_multi_query(question, owner_sub, **retrieval_options)
    try:
        compressed = compress_passages(question, result['passages'], max_chars=max_chars, per_passage=per_passage)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    if 'adaptive_selection' in result:
        result = dict(result, adaptive_selection=dict(result['adaptive_selection'],
            compressed_count=len(compressed['passages']), context_chars=compressed['context_chars']))
    return dict(result, compression=compressed)
