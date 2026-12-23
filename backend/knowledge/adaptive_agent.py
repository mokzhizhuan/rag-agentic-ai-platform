"""Corrective RAG: retrieve, grade, escalate, answer, verify, or abstain.

The agent is read-only and bounded. It only publishes text that the existing
grounding validator accepts as literally supported by a cited sentence.
"""
import re
from time import monotonic
from typing import TypedDict

from .chat_grounding import fallback_excerpts
from .governance import suspicious
from .grounding import ABSTENTION, build_grounded_prompt, validate_grounded_answer
from .keyword_query import content_terms
from .query_profile import profile

SUFFICIENT = 0.5    # Stop searching.
MINIMUM = 0.2       # Below this, do not involve a language model at all.
RELEVANT = 0.1      # Weaker passages are shown to the user but not given to the model.
MAX_EVIDENCE = 6
_SENTENCE = re.compile(r"(?<=[.!?])\s+|(?<=[。！？])|\n+")


class State(TypedDict, total=False):
    strategies: list
    rounds: int
    evidence: dict
    links: list
    confidence: float
    grade: dict
    registry: list
    withheld: int
    attempts: int
    answer: str
    status: str
    trace: list


def _ml(question, owner, ids):
    from .ml_search import search
    return search(question, owner, document_ids=ids)


def _graph(question, owner, ids):
    from .graph_store import retrieve
    return retrieve(question, owner, document_ids=ids)


def _reauthorize(rows, owner, ids):
    from .embeddings import config
    from .retrieval_security import reauthorize_passages
    reauthorize_passages([dict(r, similarity=float(r["score"])) for r in rows], owner, ids, expected=config())


def _rewrite(question):
    """Drop question phrasing so lexical search focuses on content terms."""
    terms = " ".join(content_terms(question))
    return terms if len(terms) >= 2 and terms != question.casefold() else question


def _plan(question):
    details = profile(question)
    graph_first = details["kind"] in ("multi", "compare", "broad")
    return details, ["graph", "ml", "rewrite"] if graph_first else ["ml", "rewrite", "graph"]


def run(question, owner_sub, *, document_ids, generate=None, cancelled=lambda: False,
        timeout=90, max_rounds=3):
    """generate(prompt) -> text. Limits are checked between steps, not inside a model call."""
    if (not isinstance(document_ids, (list, tuple)) or not document_ids
            or any(type(i) is not int or i < 1 for i in document_ids)
            or len(set(document_ids)) != len(document_ids)):
        raise ValueError("Explicit unique document IDs required")
    if type(timeout) not in (int, float) or not 0 < timeout <= 300:
        raise ValueError("Invalid timeout")
    if type(max_rounds) is not int or not 1 <= max_rounds <= 3:
        raise ValueError("Invalid round limit")
    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise ValueError("Owner required")
    ids, deadline = list(document_ids), monotonic() + timeout

    def step(name, action):
        """Wrap a node with limit checks and a content-free trace entry."""
        def node(state):
            if state.get("status"):
                return {}
            if cancelled():
                return {"status": "cancelled"}
            start = monotonic()
            if start >= deadline:
                return {"status": "timeout"}
            update, label, detail = action(state)
            event = dict(detail, step=label or name, elapsed_ms=round((monotonic() - start) * 1000, 2))
            return dict(update, trace=state["trace"] + [event])
        return node

    def plan(state):
        details, strategies = _plan(question)
        return ({"strategies": strategies[:max_rounds]}, None,
                dict(kind=details["kind"], language=details["language"]))

    def retrieve(state):
        strategy = state["strategies"][state["rounds"]]
        query = _rewrite(question) if strategy == "rewrite" else question
        result = (_graph if strategy == "graph" else _ml)(query, owner_sub, ids)
        evidence = dict(state["evidence"])
        for row in result["evidence"]:
            row = dict(row, score=row.get("score", row.get("relevance", 0.0)))
            if row["chunk_id"] not in evidence or evidence[row["chunk_id"]]["score"] < row["score"]:
                evidence[row["chunk_id"]] = row
        best = sorted(evidence.values(), key=lambda r: (-r["score"], r["chunk_id"]))[:MAX_EVIDENCE]
        return (dict(evidence={r["chunk_id"]: r for r in best}, rounds=state["rounds"] + 1,
                     links=state["links"] + [l for l in result.get("links", ()) if l not in state["links"]],
                     confidence=max(state["confidence"], result["confidence"]),
                     grade=dict(confidence=result["confidence"], uncovered=len(result.get("uncovered", ())))),
                "retrieve:" + strategy, dict(found=len(result["evidence"])))

    def grade(state):
        latest = state["grade"]
        sufficient = latest["confidence"] >= SUFFICIENT and not latest["uncovered"]
        update = {"grade": dict(latest, sufficient=sufficient)}
        if sufficient or state["rounds"] >= len(state["strategies"]):
            if not state["evidence"] or state["confidence"] < MINIMUM:
                update.update(status="no_evidence", answer=ABSTENTION)
            elif generate is None:
                update["status"] = "evidence"
        return update, None, dict(sufficient=sufficient, confidence=round(latest["confidence"], 3))

    def answer(state):
        # Passages that read like instructions stay visible to the user, not to the model.
        safe = [r for r in state["evidence"].values() if not suspicious(r["text"])]
        withheld = len(state["evidence"]) - len(safe)
        rows = [r for r in safe if r["score"] >= RELEVANT]
        if not rows:
            return (dict(withheld=withheld, status="abstained", answer=ABSTENTION), None,
                    dict(attempt=0, available=False))
        if not state["registry"]:
            _reauthorize(rows, owner_sub, ids)
        registry = state["registry"] or [
            dict(citation_id=i, chunk_id=r["chunk_id"], filename=r["filename"], page=r.get("page"),
                 excerpts=[s.strip() for s in _SENTENCE.split(r["text"][:2000]) if s and s.strip()])
            for i, r in enumerate(rows, 1)]
        prompt = build_grounded_prompt(question, registry)
        if state["attempts"]:
            prompt += "\nYour previous reply was rejected. Copy complete source sentences exactly."
        try:
            text = generate(prompt).strip()
            failed = False
        except (RuntimeError, ValueError, TimeoutError):
            text, failed = "", True
        return (dict(registry=registry, withheld=withheld, answer=text, attempts=2 if failed else state["attempts"] + 1),
                None, dict(attempt=state["attempts"] + 1, available=not failed))

    def verify(state):
        text = state["answer"]
        verdict = validate_grounded_answer(text, state["registry"])["status"] if len(text) <= 16000 else "unverified"
        update = {}
        if verdict == "literal_match":
            update["status"] = "answered"
        elif verdict == "abstained":
            update["status"] = "abstained"
        elif state["attempts"] >= 2:
            text = fallback_excerpts(question, state["registry"])
            update.update(answer=text, status="abstained" if text == ABSTENTION else "excerpt")
        else:
            update["answer"] = ""  # Rejected text never leaves this node.
        return update, None, dict(verdict=verdict)

    from langgraph.graph import END, START, StateGraph
    graph = StateGraph(State)
    for name, action in (("plan", plan), ("retrieve", retrieve), ("grade_evidence", grade),
                         ("generate", answer), ("verify", verify)):
        graph.add_node(name, step("grade" if name == "grade_evidence" else name, action))
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "retrieve")
    graph.add_edge("retrieve", "grade_evidence")
    graph.add_conditional_edges("grade_evidence", lambda s: END if s.get("status") else (
        "generate" if s["grade"]["sufficient"] or s["rounds"] >= len(s["strategies"]) else "retrieve"),
        ["generate", "retrieve", END])
    graph.add_edge("generate", "verify")
    graph.add_conditional_edges("verify", lambda s: END if s.get("status") else "generate", ["generate", END])
    state = graph.compile().invoke(State(
        rounds=0, evidence={}, links=[], confidence=0.0, registry=[], withheld=0, attempts=0, answer="", trace=[]),
        config={"recursion_limit": 20})
    finished = state["status"] in ("answered", "excerpt", "abstained", "no_evidence")
    text = state["answer"] if finished else None
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", text or "")}
    kept = set(state["evidence"])
    return dict(status=state["status"], answer=text, rounds=state["rounds"], confidence=state["confidence"],
                evidence=list(state["evidence"].values()), withheld=state["withheld"],
                links=[l for l in state["links"] if l["left"] in kept and l["right"] in kept],
                citations=[{k: r[k] for k in ("citation_id", "chunk_id", "filename", "page")}
                           for r in state["registry"] if r["citation_id"] in cited],
                trace=state["trace"])
