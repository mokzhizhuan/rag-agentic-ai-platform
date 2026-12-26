"""Corrective RAG: retrieve, grade, escalate, answer, verify, or abstain.

The agent is read-only and bounded. It only publishes text that the existing
grounding validator accepts as literally supported by a cited sentence, or that
an optional calibrated verifier accepts. Research runs also split compound
questions, search each part, and show both sides when documents disagree.
"""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from hashlib import sha256
from time import monotonic
from typing import TypedDict

from core.ai_resources import queued

from . import claim_check, conflicts, query_planner
from .chat_grounding import fallback_excerpts
from .evidence_text import SENTENCE, attributes, codes, coverage, supports
from .governance import suspicious
from .grounding import ABSTENTION, build_grounded_prompt, build_paraphrase_prompt, validate_grounded_answer
from .keyword_query import content_terms
from .query_profile import profile
from .retrieval import RetrievalError

SUFFICIENT = 0.5    # Stop searching.
MINIMUM = 0.2       # Below this, do not involve a language model at all.
RELEVANT = 0.1      # Weaker passages are shown to the user but not given to the model.
MAX_EVIDENCE = 6
FINISHED = ("answered", "conflict", "excerpt", "abstained", "no_evidence")


class State(TypedDict, total=False):
    strategies: list
    targets: list
    queries: list
    rounds: int
    evidence: dict
    links: list
    confidence: float
    grade: dict
    registry: list
    withheld: int
    attempts: int
    answer: str
    conflicts: list
    unanswered: list
    verification: str
    status: str
    trace: list
    reasons: list
    older: list


def prime(questions, owner):
    from . import ml_search
    ml_search.prime(questions, owner)


def _ml(question, owner, ids):
    from .ml_search import search
    return search(question, owner, document_ids=ids)


def _together(search, parts, stop):
    """Search the parts of a question at the same time. Results keep the order of the parts, so the outcome is the same every time."""
    from django.db import connection
    if len(parts) < 2 or connection.in_atomic_block:  # Other threads cannot see what an open transaction has not saved.
        return [search(part) for part in parts if not stop()]
    context = [copy_context() for _ in parts]

    def one(part):
        try:
            return None if stop() else search(part)
        finally:
            connection.close()
    with ThreadPoolExecutor(min(len(parts), query_planner.MAX_EXPANSION)) as pool:
        waiting = [pool.submit(c.run, one, part) for c, part in zip(context, parts)]
        return [r for r in (w.result() for w in waiting) if r is not None]


def _graph(question, owner, ids):
    from .graph_store import retrieve
    return retrieve(question, owner, document_ids=ids)


def _reauthorize(rows, owner, ids):
    from .embeddings import config
    from .retrieval_security import reauthorize_passages
    reauthorize_passages([dict(r, similarity=float(r["score"])) for r in rows], owner, ids, expected=config())


def _rewrite(question):
    """Drop question phrasing so lexical search focuses on content terms."""
    terms = " ".join([*content_terms(question), *("-".join(c) for c in sorted(codes(question)))])  # Codes stay whole.
    return terms if len(terms) >= 2 and terms != question.casefold() else question


def _setting(name, default, low, high):
    """A bounded whole-number limit from the environment."""
    value = int(os.getenv(name) or default)
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


def reads_directly():
    """Whether research looks for a source statement before it asks a language model."""
    return os.getenv("RAG_RESEARCH_READER", "1") == "1"


def limits():
    return dict(expansion=_setting("RAG_RESEARCH_EXPANSION", 3, 0, query_planner.MAX_EXPANSION),
                evidence=_setting("RAG_RESEARCH_EVIDENCE", 8, 2, 12),
                characters=_setting("RAG_RESEARCH_CHARACTERS", 12000, 1000, 16000),
                seconds=_setting("RAG_RESEARCH_SECONDS", 90, 5, 300))


def _best(rows, targets, size):
    """Highest scores, but keep the best passage for every part of the question first."""
    ranked = sorted(rows, key=lambda r: (-r["score"], r["chunk_id"]))
    first = []
    for target in targets if len(targets) > 1 else ():
        row = max(ranked, key=lambda r: (coverage(target, r["text"]), r["score"]), default=None)
        if row and row not in first:
            first.append(row)
    return (first + [r for r in ranked if r not in first])[:size]


def _context(row, evidence):
    """The passages that lead to this one, so a second-hop fact can be judged with them."""
    return "\n".join(evidence[s["chunk_id"]]["text"] for s in row.get("path") or () if s["chunk_id"] in evidence)


def _excerpts(targets, registry, evidence):
    """For each part, the single source sentence that covers it best, if one clearly does."""
    lines, missing = [], []
    for target in targets:
        best = None
        for entry in registry:
            row = evidence[entry["chunk_id"]]
            for text in entry["excerpts"]:
                share = coverage(target, text)
                if share >= .5 and supports(target, text) and coverage(target, row["text"]) >= .7:
                    if best is None or (share, row["score"]) > best[0]:
                        best = (share, row["score"]), f"{' '.join(text.split())} [{entry['citation_id']}]"
        if best is None:
            missing.append(target)
        elif best[1] not in lines:
            lines.append(best[1])
    return lines, missing


def _entailed(claims, registry, verifier):
    """Every claim must be literal or independently labelled "supported" by the verifier."""
    texts = {r["citation_id"]: "\n".join(r["excerpts"]) for r in registry}
    return bool(claims) and all(c["citation_valid"] and (c["literal_support"] or verifier.check(
        c["text"], "\n".join(texts[n] for n in c["citations"])) == "supported"
        and not claim_check.problem(c["text"], "\n".join(texts[n] for n in c["citations"]))) for c in claims)


def checkpoint(state):
    """JSON-safe progress without passage, draft or conflict text."""
    rows = [{k: v for k, v in r.items() if k in ("chunk_id", "document_id", "score", "path")} for r in state["evidence"].values()]
    keep = ("strategies", "targets", "queries", "rounds", "links", "confidence", "grade", "trace")
    digest = {str(r["chunk_id"]): sha256(r["text"].encode()).hexdigest() for r in state["evidence"].values()}
    return json.loads(json.dumps(dict({k: state[k] for k in keep if k in state}, evidence=rows, digests=digest)))


def restore(saved, owner, ids):
    """Rebuild state from current rows, or return None when anything is missing or changed."""
    from .models import KnowledgeChunk
    chunks = {c.pk: c for c in KnowledgeChunk.objects.select_related("document").filter(
        pk__in=[r["chunk_id"] for r in saved["evidence"]], document__owner_sub=owner, document_id__in=ids)}
    evidence = {}
    for row in saved["evidence"]:
        chunk = chunks.get(row["chunk_id"])
        if chunk is None or sha256(chunk.text.encode()).hexdigest() != saved["digests"][str(row["chunk_id"])]:
            return None
        evidence[chunk.pk] = dict(row, text=chunk.text, filename=chunk.document.filename, page=chunk.page,
                                  chunk_index=chunk.index)
    if evidence:
        try:
            _reauthorize(list(evidence.values()), owner, ids)
        except ValueError:
            return None
    return dict({k: v for k, v in saved.items() if k != "digests"}, evidence=evidence, registry=[], withheld=0,
                attempts=0, answer="", conflicts=[], unanswered=[], verification="", reasons=[], older=[])


def _plan(question):
    details = profile(question)
    graph_first = details["kind"] in ("multi", "compare", "broad")
    return details, ["graph", "ml", "rewrite"] if graph_first else ["ml", "rewrite", "graph"]


def run(question, owner_sub, **options):
    """Run to completion. See iterate() for the options."""
    for kind, value in iterate(question, owner_sub, **options):
        if kind == "result":
            return value


def iterate(question, owner_sub, *, document_ids, generate=None, cancelled=lambda: False,
            timeout=None, max_rounds=3, research=False, verifier=None, checkpoints=False, resume=None):
    """Yield ("step", trace entry) while working, then ("result", outcome).

    generate(prompt) -> text. Limits are checked between steps, not inside a
    model call. Steps carry no question, source or draft text. With
    checkpoints=True, ("checkpoint", state) follows each search step; it holds
    passage IDs and scores but no passage or draft text. Pass it as resume to
    continue: passages are read again under the owner's current access, and the
    work starts over if any of them changed.
    """
    caps = limits() if research else dict(expansion=0, evidence=MAX_EVIDENCE, characters=12000, seconds=90)
    timeout = caps["seconds"] if timeout is None else timeout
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
    spent, began, waited = {}, monotonic(), queued.get()

    def spend(name, milliseconds):
        spent[name] = spent.get(name, 0.0) + milliseconds

    def timed(name, action, *args):
        start = monotonic()
        try:
            return action(*args)
        finally:
            spend(name, (monotonic() - start) * 1000)

    def note(result):
        """Add up what the searches report about themselves."""
        for name, stage in (("embedding", "embedding"), ("lexical", "retrieval"), ("database", "retrieval"), ("rerank", "reranking"), ("expansion", "graph"), ("indexing", "graph")):
            if result.get("timings", {}).get(name):
                spend(stage, result["timings"][name])
        return result
    direct = research and reads_directly()

    def ask(prompt):
        """One yes/no question to the local model, or None when it cannot answer in time."""
        if cancelled() or monotonic() >= deadline:
            return None
        try:
            return timed("judging", generate, prompt, True)
        except (RuntimeError, ValueError, TimeoutError):
            return None
    from .evidence_reader import calibrated
    judge = ask if direct and generate is not None and getattr(generate, "scores", False) and calibrated() else None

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
        update, detail = {}, dict(kind=details["kind"], language=details["language"])
        if research:
            planned = query_planner.plan(question, caps["expansion"])
            update = dict(queries=planned["queries"], targets=planned["queries"][1:] or planned["queries"])
            detail.update(kind=planned["kind"], queries=len(planned["queries"]))
            if len(planned["queries"]) > 1:
                strategies = ["graph", "ml", "rewrite"]
            if direct:  # The cheapest search comes first; it is often enough.
                strategies = ["ml", "graph", "rewrite"]
        return dict(update, strategies=strategies[:max_rounds]), None, detail

    def retrieve(state):
        strategy = state["strategies"][state["rounds"]]
        query = _rewrite(question) if strategy == "rewrite" else question
        if research and state["rounds"] == 0 and len(state["queries"]) > 1:
            timed("embedding", prime, state["queries"], owner_sub)  # One embedding call for all parts.
        try:
            result = note((_graph if strategy == "graph" else _ml)(query, owner_sub, ids))
        except RetrievalError:
            if strategy != "graph" or not research:
                raise
            result = note(_ml(query, owner_sub, ids))  # Same scope; only connected evidence is lost.
        evidence, found = dict(state["evidence"]), list(result["evidence"])
        if research and state["rounds"] == 0:
            for part in _together(lambda part: _ml(part, owner_sub, ids), state["queries"][1:], lambda: cancelled() or monotonic() >= deadline):
                found += note(part)["evidence"]
        for row in found:
            row = dict(row, score=row.get("score", row.get("relevance", 0.0)))
            if row["chunk_id"] not in evidence or evidence[row["chunk_id"]]["score"] < row["score"]:
                evidence[row["chunk_id"]] = row
        best = _best(evidence.values(), state["targets"], caps["evidence"])
        uncovered = (sum(not any(supports(t, r["text"], _context(r, evidence)) for r in best) for t in state["targets"])
                     if research else len(result.get("uncovered", ())))
        return (dict(evidence={r["chunk_id"]: r for r in best}, rounds=state["rounds"] + 1,
                     links=state["links"] + [l for l in result.get("links", ()) if l not in state["links"]],
                     confidence=max(state["confidence"], result["confidence"]),
                     grade=dict(confidence=result["confidence"], uncovered=uncovered)),
                "retrieve:" + strategy, dict(found=len({r["chunk_id"] for r in found})))

    def read(state):
        """Settle what the sources state outright. Text here is copied from them, never written by a model."""
        from . import evidence_reader
        outcomes, rows = timed("reading", evidence_reader.read, question, state["targets"], owner_sub, ids, state["evidence"].values(), judge)
        solved = [o for o in outcomes if o["status"] in evidence_reader.SOLVED]
        reasons = [dict(question=o["target"], reason=o["status"], **({"choices": o["choices"]} if o.get("choices") else {})) for o in outcomes if o["status"] not in evidence_reader.SOLVED]
        # On the first sealed set a model was asked 7 times about facts the reader had missed: no right answer, one wrong one.
        final = not any(o["open"] for o in outcomes if o["status"] not in evidence_reader.SOLVED)
        if reasons and not final and (generate is not None or state["rounds"] < len(state["strategies"])):
            return dict(reasons=reasons)  # Another search or one careful model attempt may still help.
        if generate is None and not solved:
            return dict(reasons=reasons)
        evidence, registry, lines, older, found = dict(state["evidence"]), {}, [], [], []
        for o in solved:
            for s in [*o.get("through", ()), *o["use"], *o["older"]]:
                pk = s.row["chunk_id"]
                entry = registry.setdefault(pk, dict(citation_id=len(registry) + 1, chunk_id=pk, filename=s.row["filename"], page=s.row["page"], excerpts=[]))
                entry["excerpts"] += [p for p in s.parts if p not in entry["excerpts"]]
                evidence[pk] = dict(rows[pk], score=max(rows[pk]["score"], SUFFICIENT))
                for part in s.parts:
                    line = f"{part} [{entry['citation_id']}]"
                    if line not in lines:
                        lines.append(line)
                        older += [line] if any(s is x for x in o["older"]) else []
            steps = [dict(chunk_id=s.row["chunk_id"], entity=name) for s, name in zip(o.get("through", ()), o.get("links", ()))]
            for s in o["use"] if steps else ():
                evidence[s.row["chunk_id"]]["path"] = [step for step in steps if step["chunk_id"] != s.row["chunk_id"]]
            if o["status"] == "contradiction":
                sides = o["use"]
                found.append(dict(kind="value", years=sorted({str(s.date.year) for s in sides if s.date}), statements=[
                    dict(chunk_id=s.row["chunk_id"], document_id=s.row["document_id"], filename=s.row["filename"], text=s.text) for s in sides]))
        answer = "\n".join(lines)
        if answer and validate_grounded_answer(answer, list(registry.values()))["status"] != "literal_match":
            return dict(reasons=reasons)
        used = sorted(evidence.values(), key=lambda r: (r["chunk_id"] not in registry, -r["score"]))[:max(caps["evidence"], len(registry))]
        return dict(reasons=reasons, withheld=sum(suspicious(r["text"]) for r in state["evidence"].values()), answer=answer or ABSTENTION, evidence={r["chunk_id"]: r for r in used}, registry=list(registry.values()), conflicts=found, older=older,
                    unanswered=[r["question"] for r in reasons], confidence=max(state["confidence"], SUFFICIENT) if solved else state["confidence"],
                    status="conflict" if found else "answered" if solved else "abstained", verification="literal" if solved else "")

    def grade(state):
        latest = state["grade"]
        if direct and (latest["confidence"] >= MINIMUM or state["evidence"]):
            settled = read(state)
            if settled.get("status"):
                return settled, "read", dict(solved=settled["status"] != "abstained", reasons=[r["reason"] for r in settled["reasons"]])
            state = dict(state, **settled)
        sufficient = latest["confidence"] >= SUFFICIENT and not latest["uncovered"]
        update = {"grade": dict(latest, sufficient=sufficient), "reasons": state["reasons"]}
        if sufficient or state["rounds"] >= len(state["strategies"]):
            if not state["evidence"] or state["confidence"] < MINIMUM:
                update.update(status="no_evidence", answer=ABSTENTION)
            elif generate is None:
                update["status"] = "evidence"
        return update, None, dict(sufficient=sufficient, confidence=round(latest["confidence"], 3))

    def disagreement(state, registry):
        """Both sides of a relevant conflict, plus excerpts for the other parts of the question."""
        rows = [state["evidence"][r["chunk_id"]] for r in registry]
        found = [c for c in conflicts.find(rows) if any(
            supports(t, s["text"]) and coverage(t, s["text"]) >= .5 for t in state["targets"] for s in c["statements"])]
        if not found:
            return None
        numbers = {r["chunk_id"]: r["citation_id"] for r in registry}
        lines, open_parts = [], []
        for target in state["targets"]:
            if not any(supports(target, s["text"]) for c in found for s in c["statements"]):
                open_parts.append(target)
        for conflict in found:
            for statement in conflict["statements"]:
                line = f"{' '.join(statement['text'].split())} [{numbers[statement['chunk_id']]}]"
                if line not in lines:
                    lines.append(line)
        others, missing = _excerpts(open_parts, registry, state["evidence"])
        text = "\n".join(lines + [l for l in others if l not in lines])
        if validate_grounded_answer(text, registry)["status"] != "literal_match":
            return None
        return dict(conflicts=found, unanswered=missing, answer=text, status="conflict", verification="literal")

    def answer(state):
        # Passages that read like instructions stay visible to the user, not to the model.
        safe = [r for r in state["evidence"].values() if not suspicious(r["text"])]
        withheld = len(state["evidence"]) - len(safe)
        # Ranking alone must not hide the other side of a disagreement.
        rows = [r for r in safe if r["score"] >= RELEVANT
                or research and any(supports(t, r["text"]) for t in state["targets"])]
        if not rows:
            return (dict(withheld=withheld, status="abstained", answer=ABSTENTION), None,
                    dict(attempt=0, available=False))
        if not state["registry"]:
            _reauthorize(rows, owner_sub, ids)
        registry = state["registry"] or [
            dict(citation_id=i, chunk_id=r["chunk_id"], filename=r["filename"], page=r.get("page"),
                 excerpts=[s.strip() for s in SENTENCE.split(r["text"][:min(2000, caps["characters"] // len(rows))]) if s and s.strip()])
            for i, r in enumerate(rows, 1)]
        if research and not state["attempts"]:
            settled = disagreement(state, registry)
            if settled:
                return dict(settled, registry=registry, withheld=withheld), "compare", dict(conflicts=len(settled["conflicts"]))
        prompt = (build_paraphrase_prompt if verifier else build_grounded_prompt)(question, registry)
        if state["attempts"]:
            prompt += "\nYour previous reply was rejected. Copy complete source sentences exactly."
        try:
            text = timed("generation", generate, prompt).strip()
            failed = False
        except (RuntimeError, ValueError, TimeoutError):
            text, failed = "", True
        return (dict(registry=registry, withheld=withheld, answer=text, attempts=2 if failed else state["attempts"] + 1),
                None, dict(attempt=state["attempts"] + 1, available=not failed))

    def context(target, claim, rows, evidence):
        """Evidence that may complete a claim: the path to it, or its passage when that names no asked attribute."""
        texts = []
        for number in claim["citations"]:
            if rows[number].get("path"):
                texts += [_context(rows[number], evidence), rows[number]["text"]]
            elif not attributes(target):
                texts.append(rows[number]["text"])
        return "\n".join(texts)

    def verify(state):
        text = state["answer"]
        checked = (validate_grounded_answer(text, state["registry"]) if len(text) <= 16000
                   else dict(status="unverified", claims=[]))
        verdict, update = checked["status"], {}
        if verifier and verdict in ("partial", "unverified") and _entailed(checked["claims"], state["registry"], verifier):
            verdict = "entailed"
        if research and verdict in ("literal_match", "entailed"):
            # A true sentence can still answer a different question.
            rows = {r["citation_id"]: state["evidence"][r["chunk_id"]] for r in state["registry"]}
            judged = {t: [supports(t, c["text"], context(t, c, rows, state["evidence"])) for c in checked["claims"]]
                      for t in state["targets"]}
            update["unanswered"] = [t for t, results in judged.items() if True not in results]
            if not any(result is not False for results in judged.values() for result in results):
                verdict = "off_topic"
            elif len(update["unanswered"]) == len(judged):
                verdict = "related"
        if verdict in ("literal_match", "entailed"):
            update.update(status="answered", verification="literal" if verdict == "literal_match" else "entailed")
        elif verdict == "related" and not direct:
            update.update(status="excerpt", verification="literal")
        elif verdict == "abstained":
            update["status"] = "abstained"
        elif direct:
            # The sources state no matching fact and the model's text did not hold up: say so instead of quoting something near.
            update.update(answer=ABSTENTION, status="abstained", verification="")
        elif state["attempts"] >= 2 and research:
            lines, missing = _excerpts(state["targets"], state["registry"], state["evidence"])
            update.update(answer="\n".join(lines) or ABSTENTION, status="excerpt" if lines else "abstained",
                          unanswered=missing, verification="literal" if lines else "")
        elif state["attempts"] >= 2:
            text = fallback_excerpts(question, state["registry"])
            update.update(answer=text, status="abstained" if text == ABSTENTION else "excerpt")
        else:
            update["answer"] = ""  # Rejected text never leaves this node.
        return update, None, dict(verdict=verdict)

    from langgraph.graph import END, START, StateGraph
    graph = StateGraph(State)
    for name, action in (("plan", plan), ("retrieve", retrieve), ("grade_evidence", grade),
                         ("generate", answer), ("verify", lambda state: timed("validation", verify, state))):
        graph.add_node(name, step("grade" if name == "grade_evidence" else name, action))
    after_grade = lambda s: END if s.get("status") else (
        "generate" if s["grade"]["sufficient"] or s["rounds"] >= len(s["strategies"]) else "retrieve")
    # A continued run starts after its last finished step. Only a graded one has something to decide.
    after = dict(plan=lambda s: "retrieve", retrieve=lambda s: "grade_evidence", grade=after_grade)
    graph.add_conditional_edges(START, lambda s: after[s["trace"][-1]["step"].split(":")[0]](s) if s["trace"] else "plan",
                                ["plan", "retrieve", "grade_evidence", "generate", END])
    graph.add_edge("plan", "retrieve")
    graph.add_edge("retrieve", "grade_evidence")
    graph.add_conditional_edges("grade_evidence", after_grade, ["generate", "retrieve", END])
    graph.add_conditional_edges("generate", lambda s: END if s.get("status") else "verify", ["verify", END])
    graph.add_conditional_edges("verify", lambda s: END if s.get("status") else "generate", ["generate", END])
    state = State(rounds=0, evidence={}, links=[], confidence=0.0, registry=[], withheld=0, attempts=0, answer="",
                  trace=[], queries=[question], targets=[question], conflicts=[], unanswered=[], verification="", reasons=[], older=[])
    state = restore(resume, owner_sub, ids) or state if resume else state
    seen = len(state["trace"])
    for state in graph.compile().stream(state, config={"recursion_limit": 20}, stream_mode="values"):
        for event in state["trace"][seen:]:
            yield "step", event
        fresh, seen = len(state["trace"]) > seen, len(state["trace"])
        if checkpoints and fresh and not state.get("status") and not state["attempts"]:
            yield "checkpoint", checkpoint(state)
    if state["evidence"]:
        # Access can end while a model is writing, so check again before anything is shown.
        try:
            timed("validation", _reauthorize, list(state["evidence"].values()), owner_sub, ids)
        except ValueError:
            state = dict(state, status="withdrawn", answer="", evidence={}, links=[], registry=[], conflicts=[], confidence=0.0)
    text = state["answer"] if state["status"] in FINISHED else None
    support = None
    if research and text and text != ABSTENTION:
        # The last look at every statement. One that does not hold takes the whole answer with it: nothing is shown half checked.
        support = claim_check.summary(claim_check.review(validate_grounded_answer(text, state["registry"])["claims"], state["registry"], state["evidence"]), state["unanswered"])
        if support["supported"] < support["claims"]:
            state, text = dict(state, status="abstained", answer=ABSTENTION, conflicts=[], older=[], unanswered=list(state["targets"]), verification=""), ABSTENTION
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", text or "")}
    kept = set(state["evidence"])
    result = dict(status=state["status"], answer=text, rounds=state["rounds"], confidence=state["confidence"],
                  evidence=list(state["evidence"].values()), withheld=state["withheld"],
                  links=[l for l in state["links"] if l["left"] in kept and l["right"] in kept],
                  citations=[{k: r[k] for k in ("citation_id", "chunk_id", "filename", "page")}
                             for r in state["registry"] if r["citation_id"] in cited],
                  trace=state["trace"])
    if research:
        result.update(support=support, questions=state["queries"], conflicts=state["conflicts"], unanswered=state["unanswered"],
                      verification=state["verification"], reasons=state["reasons"] if state["status"] != "answered" or state["unanswered"] else [],
                      older=state["older"], timings={k: round(v, 2) for k, v in dict(
                          spent, queue=queued.get() - waited, total=(monotonic() - began) * 1000).items()})
    yield "result", result
