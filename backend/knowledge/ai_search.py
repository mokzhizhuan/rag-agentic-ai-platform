"""Validated entry point for the AI search endpoint."""
import os

from . import adaptive_agent, entailment, evidence_routing, governance, graph_store, ml_search, model_router
from .embedding_cache import VectorCache
from .embeddings import config

MODES = ("ml", "graph", "agent", "research")
ANSWERING = ("agent", "research")
EVIDENCE = ("chunk_id", "document_id", "filename", "page", "chunk_index", "hop", "path", "clauses")


class NoReply(Exception):
    """The model answered neither yes nor no."""


def normalize(data):
    if not isinstance(data, dict) or set(data) - {"answer"} != {"question", "ids", "mode"}:
        raise ValueError("Invalid request")
    question, ids, mode, answer = data["question"], data["ids"], data["mode"], data.get("answer", False)
    if (type(answer) is not bool or (answer and mode not in ANSWERING) or mode not in MODES or not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000
            or not isinstance(ids, list) or not 1 <= len(ids) <= 20
            or any(type(i) is not int or not 0 < i < 2**63 for i in ids) or len(set(ids)) != len(ids)):
        raise ValueError("Invalid request")
    return question.strip(), ids, mode, answer


def public(rows):
    return [dict({k: r[k] for k in EVIDENCE if k in r}, excerpt=r["text"][:1200],
                 score=round(r.get("score", r.get("relevance", 0)), 4)) for r in rows]


judgements = VectorCache()  # What the model said about evidence: numbers only, 15 minutes, per person.


def generator(question, owner, ids, *, request=lambda: None, cancelled=lambda: False):
    """Bind the router to this owner and collect usage. request() gives each call its idempotency ID."""
    model = model_router.default_router()
    usage = dict(route=None, tier=None, input_tokens=0, output_tokens=0, cost_micros=0, calls=0,
                 budget_reached=False)
    level = model_router.difficulty(question, len(ids))
    routed = evidence_routing.enabled()
    judge_model = evidence_routing.policy()["judge_model"] if routed else os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")

    def generate(prompt, scored=False):
        """The model's text, or with scored=True how likely its answer to a yes/no question is "yes" (None if unknown)."""
        if scored and os.getenv("RAG_REUSE_JUDGEMENTS", "1") == "1":
            # The prompt holds the passages as they were just read with this owner's access, so another
            # owner, another version or another question is another entry. Nothing is kept as text.
            try:
                return judgements.get_many(owner, "judge", judge_model, [prompt], lambda _: [[judged(prompt)]])[0][0]
            except NoReply:
                return None
        return ask(prompt, scored)

    def judged(prompt):
        value = ask(prompt, True)
        if value is None:
            raise NoReply  # Never remembered.
        return value

    def ask(prompt, scored):
        try:
            result = ((model_router.judge_router(judge_model) if routed else model).generate(prompt, owner, difficulty=1, request_id=request(), cancelled=cancelled, limit=1, timeout=45 if evidence_routing.compact() else 20, scored=True) if scored
                      else model.generate(prompt, owner, difficulty=level, request_id=request(), cancelled=cancelled))
        except model_router.BudgetExceeded:
            usage["budget_reached"] = True
            raise
        usage.update(route=result["route"], tier=result["tier"], calls=usage["calls"] + 1)
        if result["fallback_reason"]:  # Present only when the first choice did not answer.
            usage["fallback_reason"] = result["fallback_reason"]
        for key in ("input_tokens", "output_tokens", "cost_micros"):
            usage[key] += result[key]
        return result["probability"] if scored else result["answer"]
    generate.scores = True  # It can also answer yes/no questions with a probability.
    return generate, usage


def verifier(owner):
    return entailment.load(owner)


def run(data, owner):
    question, ids, mode, answer = normalize(data)
    if config()[0] != "ollama":
        raise ValueError("Local embeddings required")
    from .research_chat import enabled
    if mode == "research" and not enabled():
        raise ValueError("Research mode is switched off")
    engine = {"ml": ml_search.search, "graph": graph_store.retrieve}.get(mode, adaptive_agent.run)
    options, usage = {"research": True} if mode == "research" else {}, None
    if answer:
        options["generate"], usage = generator(question, owner, ids)
        if mode == "research":
            options["verifier"] = verifier(owner)
    result = engine(question, owner, document_ids=ids, **options)
    keep = ("confidence", "links", "timings", "lexical", "reranker", "reranker_source", "questions", "uncovered",
            "status", "answer", "citations", "rounds", "trace", "withheld", "conflicts", "unanswered", "verification",
            "ambiguous", "reasons", "older", "support")
    if answer:  # Fail closed: an answer that cannot be audited is not returned.
        governance.audit(owner, "answer", dict(
            status=result["status"], documents=ids, cited=[c["chunk_id"] for c in result["citations"]],
            route=usage["route"], withheld=result["withheld"]))
    response = dict({k: result[k] for k in keep if k in result}, mode=mode, evidence=public(result["evidence"]))
    return dict(response, model=usage) if usage else response
