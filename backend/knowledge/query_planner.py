"""Bounded, deterministic query planning. The original question is always searched first."""
import re

from .entity_extraction import mentions
from .evidence_text import attributes
from .query_profile import profile

MAX_EXPANSION = 3
_COMPARE_WORDS = re.compile(
    r"\b(?:please\s+)?compare\b|\b(?:what(?:'s| is| are) the )?differences?\s+between\b|\bdo(?:es)?\b(?=.*\bdiffer\b)|\bdiffer\b|\bversus\b|\bvs\b\.?"
    r"|请?(?:比较|对比)(?:一下)?|有(?:什么|何)(?:区别|不同)|的?区别|を?比較(?:して(?:ください)?|する)?|の?違い(?:は(?:何|なん)ですか)?"
    r"|(?:을|를)?\s?비교(?:해\s?(?:줘|주세요))?|(?:의\s?)?차이(?:점)?(?:는|가)?", re.I)
_JOIN = re.compile(r"\s*(?:,|、|，|\band\b|\bor\b|\bwith\b|和|与|跟|以及|と|및|(?<=[가-힣A-Za-z0-9])[와과](?=\s))\s*", re.I)
_EDGES = " \t,.?!、，。？！;；:：和与跟とや및와과랑의はがをの는은을를"


def _tidy(text):
    text = re.sub(r"\s+", " ", text).strip(_EDGES)
    return re.sub(r"^(?:and|or|with|between|of)\s+|\s+(?:and|or|with|between|of|the)$", "", text, flags=re.I).strip(_EDGES)


def _without(text, others):
    for label in sorted(others, key=len, reverse=True):
        joined = rf"(?:{_JOIN.pattern}){re.escape(label)}|{re.escape(label)}(?:{_JOIN.pattern})|{re.escape(label)}"
        text = re.sub(joined, " ", text, count=1, flags=re.I)
    return _tidy(re.sub(r"\b(of|between)\s+(?:and|or)\b", r"\1", re.sub(r"\s+", " ", text), flags=re.I))


def only(question, name, names):
    """The question about one of several things it names, without the others."""
    return _without(question, [n for n in names if n != name])


def _entities(text):
    """Entities in the question, leaving out a second name given in brackets."""
    return list(dict.fromkeys(m["label"] for m in mentions(text) if not m["alias_of"]))


def plan(question, limit=MAX_EXPANSION):
    """Return the query profile plus the queries to run: the question, then up to ``limit`` parts."""
    if type(limit) is not int or not 0 <= limit <= MAX_EXPANSION:
        raise ValueError("Query expansion must be between 0 and 3")
    details = profile(question)
    question, parts, names = question.strip(), details["clauses"], _entities(question)
    if details["kind"] == "compare":
        body = _COMPARE_WORDS.sub(" ", question)
        if len(names) >= 2:
            extra = [_without(body, [n for n in names if n != name]) for name in names]
        else:
            sides = [_tidy(s) for s in _JOIN.split(_tidy(body), maxsplit=1)]
            extra = sides if len(sides) == 2 and all(len(s) >= 2 for s in sides) else []
    elif len(parts) > 1:
        # A later clause often says "it"; carry over the only name the question gives.
        extra = [p if len(names) != 1 or names[0] in p else f"{names[0]} {p}" for p in parts]
    elif len(names) >= 2:
        extra = [_tidy(s) for s in _JOIN.split(question) if any(n in s for n in names)]
        extra = extra if len(extra) > 1 else []
    elif len(names) == 1:
        # "the price of X and its warranty": one name, several attributes.
        extra = [_tidy(s) for s in _JOIN.split(question)]
        asked = [attributes(s) for s in extra]
        extra = ([s if names[0] in s else f"{names[0]} {s}" for s in extra]
                 if len(extra) > 1 and all(asked) and len(set(map(frozenset, asked))) == len(extra) else [])
    else:
        extra = []
    seen, queries = {question.casefold()}, [question]
    for query in extra:
        if len(query) >= 2 and query.casefold() not in seen and len(queries) <= limit:
            seen.add(query.casefold())
            queries.append(query)
    kind = "multi" if len(queries) > 1 and details["kind"] == "lookup" else details["kind"]
    return dict(details, kind=kind, queries=queries)
