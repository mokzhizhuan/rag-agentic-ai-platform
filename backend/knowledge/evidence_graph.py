"""Request-local graph over authorized Batch 1 hits. No global document lookup."""
import re
import unicodedata
from itertools import combinations

from .advanced_search import search

_SPLIT = re.compile(r"[?？;；。\n]+|\band\s+(?=what|when|where|which|why|how|who)|以及|そして|그리고", re.I)
_CODE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z]{2,12}-[0-9]{1,10}|[A-Z]{3,12})(?![A-Za-z0-9])")


def decompose(question):
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise ValueError("Expected 2 to 1000 characters")
    question = question.strip()
    pieces = list(dict.fromkeys(p.strip() for p in _SPLIT.split(question)
                                if len(p.strip()) >= 2))
    return pieces if 2 <= len(pieces) <= 4 else [question]


def _normalize(value):
    return unicodedata.normalize("NFKC", value).casefold()


def _entities(text, hints):
    text = text[:12000]
    normalized = _normalize(text)
    values = {_normalize(m.group()) for m in _CODE.finditer(text)}
    for hint in hints:
        if hint.isascii():
            found = re.search(r"(?<![a-z0-9])" + re.escape(hint) + r"(?![a-z0-9])", normalized)
        else:
            found = hint in normalized
        if found:
            values.add(hint)
    return set(sorted(values)[:32])


def retrieve_graph(question, owner_sub, *, document_ids=None, metadata_filters=None,
                   entities=(), top_k=6):
    """Return cited evidence, cross-document links and per-clause coverage."""
    parts = decompose(question)
    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise ValueError("Owner required")
    if type(top_k) is not int or not 1 <= top_k <= 12:
        raise ValueError("Invalid result count")
    if not isinstance(entities, (tuple, list)) or len(entities) > 16 or any(
            not isinstance(e, str) or not 2 <= len(e.strip()) <= 80 for e in entities):
        raise ValueError("Invalid entity hints")
    hints = {_normalize(e.strip()) for e in entities}
    rows, scores, matches, terms = {}, {}, {}, {}
    for i, part in enumerate(parts):
        hits = search(part, owner_sub, document_ids=document_ids,
                      metadata_filters=metadata_filters, top_k=8)["advanced"]
        for rank, hit in enumerate(hits, 1):
            pk = hit["chunk_id"]
            if document_ids is not None and hit["document_id"] not in document_ids:
                raise ValueError("Unexpected document outside scope")
            if i in matches.setdefault(pk, []):
                continue
            matches[pk].append(i)
            rows[pk] = hit
            scores[pk] = scores.get(pk, 0) + 1 / (10 + rank)
            terms[pk] = _entities(hit["text"], hints)

    edges = []
    neighbors = {pk: set() for pk in rows}
    for a, b in combinations(sorted(rows), 2):
        shared = terms[a] & terms[b]
        if shared and rows[a]["document_id"] != rows[b]["document_id"]:
            neighbors[a].add(b)
            neighbors[b].add(a)
            edges.append(dict(left=a, right=b, entities=sorted(shared)))
    # Two rounds of degree-normalized propagation retain most first-stage relevance.
    weights = scores.copy()
    for _ in range(2):
        weights = {pk: 0.8 * scores[pk] + 0.2 * sum(
            weights[n] / len(neighbors[n]) for n in sorted(neighbors[pk]))
            for pk in rows}
    selected, covered, docs = [], set(), set()
    while len(selected) < min(top_k, len(rows)):
        def priority(pk):
            return (len(set(matches[pk]) - covered),
                    weights[pk] * (1.15 if rows[pk]["document_id"] not in docs else 1),
                    -pk)
        best = max(sorted(set(rows) - set(selected)), key=priority)
        selected.append(best)
        covered.update(matches[best])
        docs.add(rows[best]["document_id"])
    evidence = []
    for pk in selected:
        hit = rows[pk]
        evidence.append(dict(chunk_id=pk, document_id=hit["document_id"],
                             filename=hit["filename"], page=hit.get("page"),
                             chunk_index=hit["chunk_index"], excerpt=hit["text"][:1200],
                             clauses=matches[pk], graph_score=weights[pk]))
    links = [e for e in edges if e["left"] in selected and e["right"] in selected]
    return dict(questions=parts, evidence=evidence, links=links,
                uncovered=[i for i in range(len(parts)) if i not in covered],
                document_count=len(docs))
