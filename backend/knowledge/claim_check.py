"""Check every statement of an answer against the passages it cites, one by one.

These rules only ever reject. Passing them means that no number, unit, code, name or
negation differs; whether the wording follows is decided by the literal or entailment check.
"""
import re

from .conflicts import _NEGATED, _values
from .entity_extraction import mentions
from .evidence_text import codes, fold

_DIGITS = re.compile(r"\d+(?:[.,:]\d+)*")


def _numbers(text):
    return {n.replace(",", "") for n in _DIGITS.findall(fold(text))}


def problem(claim, source):
    """Why a statement cannot rest on the cited text, or an empty string."""
    if not codes(claim) <= codes(source):
        return "identity"
    if not _numbers(claim) <= _numbers(source):
        return "number"
    said, given = _values(fold(claim)), {}
    for part in re.split(r"(?<=[.!?。！？\n])", fold(source)):
        for kind, value in _values(part).items():
            given.setdefault(kind, set()).add(value[:2])
    if any(value[:2] not in given.get(kind, ()) for kind, value in said.items()):
        return "unit"
    known = fold(source).casefold()
    if any(m["label"].casefold() not in known for m in mentions(claim)):
        return "identity"
    if bool(_NEGATED.search(fold(claim))) != bool(_NEGATED.search(fold(source))):
        return "negation"  # shortcut: one negation anywhere in the passage counts; look at the matching sentence if answers are lost to it.
    return ""


def review(claims, registry, evidence):
    """Per statement: its citations, whether they hold, and whether every step to them is cited too."""
    texts = {r["citation_id"]: "\n".join(r["excerpts"]) for r in registry}
    number = {r["chunk_id"]: r["citation_id"] for r in registry}
    cited = {n for c in claims for n in c["citations"]}
    steps = {number[pk]: [s["chunk_id"] for s in row.get("path") or ()] for pk, row in evidence.items() if pk in number}
    result = []
    for claim in claims:
        known = [n for n in claim["citations"] if n in texts]
        reason = ("citation" if not known or len(known) != len(claim["citations"]) else
                  "step" if any(number.get(pk) not in cited for n in known for pk in steps.get(n, ())) else
                  "" if claim["literal_support"] else problem(claim["text"], "\n".join(texts[n] for n in known)))
        result.append(dict(citations=claim["citations"], supported=not reason, literal=claim["literal_support"], **({"reason": reason} if reason else {})))
    return result


def summary(reviewed, unanswered=()):
    """Citation coverage says how much of the answer is backed by a source, not whether the answer is right."""
    total = len(reviewed)
    return dict(claims=total, supported=sum(r["supported"] for r in reviewed), cited=sum(bool(r["citations"]) for r in reviewed),
                coverage=round(sum(r["supported"] for r in reviewed) / total, 4) if total else None, partial=bool(total and unanswered), items=reviewed)
