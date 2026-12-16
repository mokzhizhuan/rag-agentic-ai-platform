"""Opt-in page-local chunking; offsets refer to unmodified extracted text."""
import math
import re

STRATEGIES = ('standard', 'semantic', 'hierarchical')
MAX_UNITS = 2000


def sentence_units(text, limit=500):
    spans = []
    for match in re.finditer(r'\S.*?(?:[.!?](?=\s|$)|(?=\n)|\Z)', text, re.S):
        start, end = match.span()
        while start < end:
            stop = min(start + limit, end)
            if stop < end:
                boundary = text.rfind(' ', start + limit // 2, stop)
                if boundary > start:
                    stop = boundary + 1
            spans.append((start, stop))
            if len(spans) > MAX_UNITS:
                raise ValueError('Advanced chunking unit limit exceeded')
            start = stop
    return spans


def _vectors(text, spans, embed):
    result = []
    dimension = None
    for i in range(0, len(spans), 12):
        batch = [text[a:b] for a, b in spans[i:i+12]]
        vectors = embed(batch)
        if len(vectors) != len(batch):
            raise ValueError('Unexpected semantic embedding count')
        for vector in vectors:
            if not vector or any(not math.isfinite(x) for x in vector):
                raise ValueError('Invalid semantic embedding')
            if dimension is None:
                dimension = len(vector)
            norm = math.hypot(*vector)
            if len(vector) != dimension or not norm or not math.isfinite(norm):
                raise ValueError('Incompatible semantic embedding')
            result.append(tuple(x / norm for x in vector))
    return result


def _group(spans, limit, vectors=None, threshold=.65):
    if not spans:
        return []
    groups = []
    start, end = spans[0]
    for i, (a, b) in enumerate(spans[1:], 1):
        boundary = vectors is not None and sum(x*y for x,y in zip(vectors[i-1], vectors[i])) < threshold
        if b - start > limit or boundary:
            groups.append((start, end))
            start = a
        end = b
    groups.append((start, end))
    return groups


def advanced_chunks(text, strategy, embed=None, *, spans=None):
    if strategy not in ('semantic', 'hierarchical'):
        raise ValueError('Unsupported advanced chunking strategy')
    spans = sentence_units(text) if spans is None else spans
    if not spans:
        return []
    if strategy == 'semantic':
        if embed is None:
            raise ValueError('Semantic embedding callback required')
        groups = _group(spans, 500, _vectors(text, spans, embed))
        return [(text[a:b], {'version': 1, 'strategy': strategy, 'start': a, 'end': b}) for a,b in groups]
    parents = _group(spans, 2000)
    output = []
    for p, q in parents:
        children = _group([(a,b) for a,b in spans if p <= a and b <= q], 500)
        for a,b in children:
            output.append((text[a:b], {'version': 1, 'strategy': strategy,
                'start': a, 'end': b, 'parent_start': p, 'parent_end': q,
                'parent_text': text[p:q]}))
    return output
