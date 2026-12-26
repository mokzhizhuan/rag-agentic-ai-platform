"""Bounded query planning. Never accepts or changes authorization parameters."""
import json
import re


def _normalize(text):
    return ' '.join(text.split())


def _valid(text):
    return isinstance(text, str) and 2 <= len(text.strip()) <= 1000


_QUOTED = re.compile(r'"([^"]+)"|“([^”]+)”|「([^」]+)」|『([^』]+)』|《([^》]+)》')
_LIMITS = re.compile(r'\b(?:only|except|without|before|after|until|since|at least|at most|more than|less than|all|every)\b|只|仅|除了|之前|之后|以上|以下|超过|不到|だけ|以外|以前|以降|より前|未満|만(?=\s)|제외|이전|이후|이상|이하|미만', re.I)


def same_conditions(original, variant):
    """Whether another wording still asks under the same conditions: codes, names, quotes, numbers, units, dates, limits and negation."""
    from .conflicts import _NEGATED, _values
    from .entity_extraction import mentions
    from .evidence_text import codes, fold
    a, b = fold(original), fold(variant)
    numbers = lambda t: sorted(re.findall(r'\d+(?:[.,:]\d+)*', t))
    quoted = lambda t: {next(filter(None, m)) for m in _QUOTED.findall(t)}
    limits = lambda t: sorted(m.casefold() for m in _LIMITS.findall(t))
    units = lambda t: {kind: value[:2] for kind, value in _values(t).items()}
    # The first word of a sentence is a capital anyway, so "Find Bluebird" only names Bluebird.
    names = lambda t: {(m['label'].partition(' ')[2] if t.startswith(m['label']) and ' ' in m['label'] else m['label']).casefold() for m in mentions(t)}
    return (codes(a) == codes(b) and numbers(a) == numbers(b) and units(a) == units(b) and quoted(original) == quoted(variant)
            and limits(a) == limits(b) and bool(_NEGATED.search(a)) == bool(_NEGATED.search(b))
            and all(n in b.casefold() for n in names(a)) and all(any(w in a.casefold() for w in n.split()[:1]) for n in names(b)))


def plan_queries(question, *, max_queries=3, rewrite=True, decompose=True,
                 assistant=None):
    """Return original-first search plan; assistant is an optional trusted callback.

    The callback receives only the question and returns a JSON string containing
    a list of search strings. Its caller must enforce provider timeout/budget.
    No retrieval or authorization decisions are made here.
    """
    if not _valid(question):
        raise ValueError('Question must contain 2-1000 characters.')
    if type(max_queries) is not int or not 1 <= max_queries <= 5:
        raise ValueError('max_queries must be between 1 and 5.')
    if type(rewrite) is not bool or type(decompose) is not bool:
        raise ValueError('Invalid query processing flags.')
    if assistant is not None and not callable(assistant):
        raise ValueError('Invalid query assistant.')
    original = question.strip()
    normalized = _normalize(original)
    queries = [original]
    seen = {normalized.casefold()}

    def add(value):
        if not _valid(value):
            return
        value = _normalize(value)
        key = value.casefold()
        if key not in seen and len(queries) < max_queries:
            queries.append(value)
            seen.add(key)

    rewritten = normalized
    if rewrite:
        # Remove only conversational wrappers, not negation, codes or entities.
        rewritten = re.sub(r'^(?:please\s+)?(?:could you|can you|would you)\s+(?:tell me|explain)\s+', '', normalized, flags=re.I)
        if not _valid(rewritten):
            rewritten = normalized
        add(rewritten)
    if decompose:
        # Split only explicit independent questions, not arbitrary noun phrases.
        parts = re.split(r'\?\s*(?:and\s+)?(?=\w)|;\s*(?=(?:what|which|who|when|where|why|how)\b)|\s+and\s+(?=(?:what|which|who|when|where|why|how)\b)', rewritten, flags=re.I)
        if len(parts) > 1:
            for part in parts:
                add(part.strip())
    status = 'disabled' if assistant is None else 'skipped'
    if assistant is not None and len(queries) < max_queries:
        try:
            raw = assistant(original)
            if not isinstance(raw, str) or len(raw) > 6000:
                raise ValueError('Invalid response size.')
            values = json.loads(raw)
            if not isinstance(values, list) or len(values) > 5 or not all(_valid(v) for v in values):
                raise ValueError('Invalid query list.')
            for value in values:
                if same_conditions(original, value):  # A nicer wording that asks something else is worse than none.
                    add(value)
            status = 'accepted'
        except Exception:
            status = 'fallback'
    return {'original_query': original, 'rewritten_query': rewritten,
            'queries': queries, 'query_count': len(queries),
            'assistant_status': status, 'planner': 'bounded-query-v1'}
