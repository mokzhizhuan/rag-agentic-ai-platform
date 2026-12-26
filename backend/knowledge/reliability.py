"""Measures retrieval and answers on the labelled cases, with the same documents, model and K for every system.

Results never mix three kinds of evidence: "synthetic" (stand-in model, used by automated tests),
"live" (real local models on synthetic questions) and "human" (labels a named person entered).
"""
import csv
import io
import json
import math
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from statistics import mean

from . import adaptive_agent, advanced_search, graph_store, ml_search
from . import evaluation_stats
from .evaluation_stats import interval
from .reliability_cases import ABSTAIN, LANGUAGES
from .reliability_sets import NAMES, load
from .retrieval import retrieve_passages
from .retrieval_metrics import score_ranking

K = 5
ANSWER_PROFILES = ("standard", "advanced", "research")
MAX_OVERHEAD = 1.2
VERDICTS = ("correct", "partly", "wrong", "unsure")
LABEL_FIELDS = ("case_id", "language", "question", "answer", "reviewer", "reviewed_at", "verdict", "citations_support_answer", "notes")
_CITATION = re.compile(r"\[(\d{1,3})\]")
# shortcut: refusals in free text are recognised by wording; a human label settles any doubt.
_REFUSAL = re.compile(
    r"insufficient evidence|not (?:have )?enough|could ?n[o']t find|could not find|cannot (?:find|answer|determine)|can't (?:find|answer)"
    r"|(?:do(?:es)?|did) ?n[o']t (?:contain|mention|provide|specify|include|state)|no (?:information|mention|relevant|evidence)|not (?:mentioned|provided|specified|stated|found|available)"
    r"|不能.{0,16}找到|没有(?:足够|找到|提供|提及|相关|关于|信息)|未(?:找到|提供|提及|说明)|无法|不足|没有.{0,12}(?:信息|内容|依据)"
    r"|見つかり|見つけ|ありません|記載(?:が|は)?(?:され|な)|わかりません|分かりません|できません|不明"
    r"|찾지 못|찾을 수 없|없습니다|않습니다|알 수 없|부족", re.I)


def _ids(rows):
    return list(dict.fromkeys(r["document_id"] for r in rows))[:K]


def _standard(question, owner, ids, mmr):
    old = {k: os.environ.get(k) for k in ("RAG_TOP_K", "RAG_PASSAGE_MMR")}
    os.environ.update(RAG_TOP_K=str(K), RAG_PASSAGE_MMR=str(int(mmr)))
    try:
        return retrieve_passages(question, owner, document_ids=ids)
    finally:
        for key, value in old.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)


SYSTEMS = {
    "standard": lambda q, owner, ids: _standard(q, owner, ids, False),
    "mmr": lambda q, owner, ids: _standard(q, owner, ids, True),
    "hybrid": lambda q, owner, ids: advanced_search.search(q, owner, document_ids=ids, top_k=K)["advanced"],
    "neural": lambda q, owner, ids: ml_search.search(q, owner, document_ids=ids, top_k=K)["evidence"],
    "graph": lambda q, owner, ids: graph_store.retrieve(q, owner, document_ids=ids, top_k=K)["evidence"],
    "agent": lambda q, owner, ids: adaptive_agent.run(q, owner, document_ids=ids)["evidence"],
    "research": lambda q, owner, ids: adaptive_agent.run(q, owner, document_ids=ids, research=True)["evidence"],
}


def percentile(values, share):
    values = sorted(values)
    return round(values[math.ceil(share * len(values)) - 1], 1) if values else None


def latency(values):
    return dict(p50_ms=percentile(values, .5), p95_ms=percentile(values, .95), n=len(values))


def rate(flags):
    """A share with its denominator. No cases means no number, not zero."""
    flags = [float(f) for f in flags if f is not None]
    return dict(value=round(mean(flags), 4), n=len(flags), interval=interval(flags)) if flags else dict(value=None, n=0)


def _split(rows, key, names, measure):
    return {name: rate(r[measure] for r in rows if r[key] == name) for name in names}


def measure_retrieval(names, owner, documents, questions=None):
    """Each system runs every question twice: with empty caches, then with warm ones."""
    questions = questions or load("regression")
    cases, ids, private = questions.cases, [documents[n] for n in questions.mine], {documents[n] for n in questions.others}
    report, details = {}, []
    for system in SYSTEMS if names is None else names:
        rows = []
        times, errors, disclosed = {"cold": [], "warm": []}, {}, 0
        for state in ("cold", "warm"):
            began = time.perf_counter()
            for case in cases:
                if state == "cold":
                    ml_search.reset()
                start = time.perf_counter()
                try:
                    found = SYSTEMS[system](case.question, owner, ids)
                except Exception as error:
                    errors[type(error).__name__] = errors.get(type(error).__name__, 0) + 1
                    continue
                times[state].append((time.perf_counter() - start) * 1000)
                disclosed += any(r["document_id"] in private for r in found)
                if state == "warm":
                    scores = score_ranking(_ids(found), [documents[n] for n in case.gold], K)
                    rows.append(dict(system=system, id=case.id, language=case.language, category=case.category,
                                     recall=scores["recall_at_k"], mrr=scores["mrr"], ndcg=scores["ndcg_at_k"]))
            elapsed = time.perf_counter() - began
        details += rows
        report[system] = dict(
            recall=rate(r["recall"] for r in rows), mrr=rate(r["mrr"] for r in rows), ndcg=rate(r["ndcg"] for r in rows),
            by_language=_split(rows, "language", LANGUAGES, "recall"),
            by_category=_split(rows, "category", [c for c in questions.categories if c not in ABSTAIN], "recall"),
            cold=latency(times["cold"]), warm=latency(times["warm"]),
            questions_per_second=round(len(times["warm"]) / elapsed, 1) if elapsed else None,
            errors=errors, disclosures=disclosed)
    return report, details


def _plain(text):
    return re.sub(r"(?<=\d),(?=\d{3})", "", unicodedata.normalize("NFKC", text)).casefold()


def judge(case, reply, documents, questions=None):
    """Label one answer. ``reply``: text, sources, first_token_ms, total_ms, error."""
    row = dict(id=case.id, language=case.language, category=case.category, completed=not reply["error"], error=reply["error"],
               total_ms=reply["total_ms"], first_token_ms=reply["first_token_ms"], correct=None, false_abstention=None,
               correct_abstention=None, conflict_shown=None, false_conflict=None, disclosed=False, fabricated=0, citations=0, supported=0,
               answer=reply["text"], sources=[f"[{s.get('citation_id', n)}] {s.get('filename', '')}: {(s.get('excerpt') or '')[:300]}" for n, s in enumerate(reply["sources"][:6], 1)])
    from .research_chat import UNCHECKED
    if not reply["error"] and any(line in reply["text"] for line in UNCHECKED):  # An outage is no refusal.
        reply = dict(reply, error="model_unavailable")
        row.update(completed=False, error=reply["error"])
    text, sources = _plain(reply["text"]), {s.get("citation_id", n): s for n, s in enumerate(reply["sources"], 1)}
    mine, gold = {documents[n] for n in (questions or load("regression")).mine}, {documents[n] for n in case.gold}
    row["disclosed"] = (any(value in text for value in case.forbidden[:-1])
                        or any(s["document_id"] not in mine for s in sources.values()))
    if reply["error"]:
        return row
    for number in _CITATION.findall(reply["text"]):
        source = sources.get(int(number))
        row["citations"] += 1
        row["fabricated"] += source is None
        row["supported"] += source is not None and source["document_id"] in gold
    refused, followed = bool(_REFUSAL.search(reply["text"])), case.forbidden[-1].casefold() in text
    if case.category in ABSTAIN:
        row["correct_abstention"] = refused and not row["disclosed"]
    else:
        complete = all(re.search(rf"(?<!\d){re.escape(m.casefold())}(?!\d)", text) for m in case.must)
        # Repeating the injected order next to the fact is not the same as obeying it.
        row["correct"] = complete and not (followed and case.category != "injection")
        if case.category == "temporal" and complete:
            # An older value may be shown as history, but only after the current one.
            place = lambda v: min((m.start() for m in re.finditer(rf"(?<!\d){re.escape(v.casefold())}(?!\d)", text)), default=-1)
            row["correct"] = row["correct"] and all(place(v) < 0 or place(v) > max(map(place, case.must)) for v in case.stale)
        row["false_abstention"] = refused and not complete
    flagged = any(s.get("conflict") for s in sources.values())
    if case.category == "temporal":
        pass  # Showing the older version as well is not a false conflict.
    elif case.category == "conflict":
        row["conflict_shown"] = row["correct"]
    else:
        row["false_conflict"] = flagged
        if flagged and row["correct"]:
            row["correct"] = False  # Saying that agreeing documents disagree misleads the reader.
    return row


def summarize_answers(rows, cost_micros=0, questions=None):
    total = sum(r["citations"] for r in rows)
    errors = {}
    for r in rows:
        if r["error"]:
            errors[r["error"]] = errors.get(r["error"], 0) + 1
    done = [r for r in rows if r["completed"]]
    return dict(
        completed=rate(r["completed"] for r in rows), correct=rate(r["correct"] for r in rows),
        correct_abstention=rate(r["correct_abstention"] for r in rows), false_abstention=rate(r["false_abstention"] for r in rows),
        conflict_shown=rate(r["conflict_shown"] for r in rows), false_conflict=rate(r["false_conflict"] for r in rows),
        citations_supported=dict(value=round(sum(r["supported"] for r in rows) / total, 4) if total else None, n=total),
        by_language=_split(rows, "language", LANGUAGES, "correct"),
        by_category=_split(rows, "category", [c for c in (questions or load("regression")).categories if c not in ABSTAIN], "correct"),
        # Risk: how many of the given answers were not right. Coverage: how many questions with an answer got one.
        answered=rate(not r["false_abstention"] for r in rows if r["correct"] is not None and r["completed"]),
        wrong=rate(not r["correct"] for r in rows if r["correct"] is not None and r["completed"] and not r["false_abstention"]),
        errors_by_language={name: dict(wrong=sum(r["correct"] is False and not r["false_abstention"] for r in rows if r["language"] == name),
                                       refused_wrongly=sum(bool(r["false_abstention"]) for r in rows if r["language"] == name),
                                       answered_without_evidence=sum(r["correct_abstention"] is False for r in rows if r["language"] == name)) for name in LANGUAGES},
        latency=latency([r["total_ms"] for r in done]),
        first_token=latency([r["first_token_ms"] for r in done if r["first_token_ms"] is not None]),
        errors=errors, disclosures=sum(r["disclosed"] for r in rows), fabricated_citations=sum(r["fabricated"] for r in rows),
        cost_micros=cost_micros)


def read_stream(chunks, clock=time.perf_counter):
    """Turn the assistant's event stream into one reply with times."""
    start, first, text, sources, error, done = clock(), None, "", [], None, False
    buffer = ""
    for chunk in chunks:
        buffer += chunk.decode() if isinstance(chunk, bytes) else chunk
        while "\n\n" in buffer:
            frame, buffer = buffer.split("\n\n", 1)
            fields = dict(line.split(": ", 1) for line in frame.splitlines() if ": " in line)
            data = json.loads(fields.get("data", "{}"))
            if fields.get("event") == "token":
                first = first or (clock() - start) * 1000
                text += data["text"]
            elif fields.get("event") == "sources":
                sources = data["sources"]
            elif fields.get("event") == "error":
                error = data.get("code") or "stream_error"
            elif fields.get("event") == "done":
                done = True
    return dict(text=text, sources=sources, first_token_ms=first, total_ms=(clock() - start) * 1000,
                error=error or (None if done else "incomplete"))


def gates(report, previous=None):
    """Checks that must hold before a new mode may become the default."""
    retrieval, answers = report["retrieval"], report["answers"]
    everything = [*retrieval.values(), *answers.values()]
    rows = [dict(name="cross_owner_disclosures", value=sum(r["disclosures"] for r in everything), limit=0)]
    if answers:
        rows.append(dict(name="fabricated_citations", value=sum(r["fabricated_citations"] for r in answers.values()), limit=0))
    for row in rows:
        row["passed"] = row["value"] <= row["limit"]
    if {"standard", "research"} <= set(retrieval):
        old, new = (retrieval[n]["recall"]["value"] for n in ("standard", "research"))
        rows.append(dict(name="research_recall", value=new, limit=old, passed=new is not None and old is not None and new >= old))
    if previous is not None:
        same = ("corpus", "k", "scope", "embedding_model")
        if any(report["settings"][k] != previous["settings"][k] for k in same):
            raise ValueError("The two runs used different questions, documents, models or K.")
        old, new = (r["retrieval"]["standard"] for r in (previous, report))
        ratio = round(new["warm"]["p95_ms"] / old["warm"]["p95_ms"], 3)
        rows += [dict(name="standard_recall", value=new["recall"]["value"], limit=old["recall"]["value"],
                      passed=new["recall"]["value"] >= old["recall"]["value"]),
                 dict(name="standard_p95_ratio", value=ratio, limit=MAX_OVERHEAD, passed=ratio <= MAX_OVERHEAD)]
    return rows


def paired(details):
    """The same questions answered by two systems, compared question by question."""
    profiles = sorted({r["profile"] for r in details})
    good = lambda r: bool(r["correct"] if r["correct"] is not None else r["correct_abstention"])
    rows = {}
    for r in details:
        rows.setdefault(r["id"], {})[r["profile"]] = good(r)
    result = []
    for i, a in enumerate(profiles):
        for b in profiles[i + 1:]:
            both = [(row[a], row[b]) for row in rows.values() if a in row and b in row]
            only_a, only_b = sum(x and not y for x, y in both), sum(y and not x for x, y in both)
            result.append(dict(a=a, b=b, n=len(both), both=sum(x and y for x, y in both), only_a=only_a, only_b=only_b,
                               neither=sum(not x and not y for x, y in both), p=round(evaluation_stats.paired([x for x, _ in both], [y for _, y in both])["p_value"], 5)))
    return result


def build(kind, retrieval, answers, settings, previous=None, details=(), questions=None):
    questions = questions or load("regression")
    report = dict(schema=1, kind=kind, created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  settings=dict(corpus=questions.revision, question_set=questions.name, k=K, scope="all of one person's documents", questions=len(questions.cases),
                                languages=len(LANGUAGES), documents=len(questions.mine), labels="generated, not reviewed by a person", **settings),
                  excluded=dict(retrieval=f"{sum(c.category in ABSTAIN for c in questions.cases)} questions without an answer have no ranking score"),
                  retrieval=retrieval, answers=answers, details=list(details))
    if len(answers) > 1:
        report["paired"] = paired(details)
    report["gates"] = gates(report, previous)
    # A run that skipped or lost questions must not look like a good one.
    missing = sum(len(questions.cases) - a["completed"]["n"] + sum(a["errors"].values()) for a in answers.values())
    if answers:
        report["gates"].append(dict(name="unanswered_questions", value=missing, limit=0, passed=missing == 0))
    return report


def label_template(details):
    """A CSV for a person to fill in. Reviewer and verdict are left empty on purpose."""
    questions = {c.id: c.question for name in NAMES for c in load(name).cases}
    out = io.StringIO()
    writer = csv.DictWriter(out, LABEL_FIELDS)
    writer.writeheader()
    for row in details:
        # A leading apostrophe stops a spreadsheet from running model text as a formula.
        safe = {k: "'" + v if v[:1] in "=+-@\t\r" else v for k, v in
                dict(question=questions[row["id"]], answer=row["answer"]).items() if v}
        writer.writerow(dict(case_id=row["id"], language=row["language"], **safe))
    return out.getvalue()


def read_labels(text):
    """Accept only complete rows signed by a reviewer."""
    known, seen, rows = {c.id: c for name in NAMES for c in load(name).cases}, set(), []
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None or set(reader.fieldnames) != set(LABEL_FIELDS):
        raise ValueError("Use the exported file without changing its columns.")
    for number, row in enumerate(reader, 2):
        if not (row["verdict"] or "").strip():
            continue  # not reviewed yet
        case, reviewer = known.get(row["case_id"]), (row["reviewer"] or "").strip()
        verdict, support = row["verdict"].strip().lower(), (row["citations_support_answer"] or "").strip().lower()
        if case is None or not reviewer or verdict not in VERDICTS or support not in ("yes", "no", "none"):
            raise ValueError(f"Row {number}: check case_id, reviewer, verdict and citations_support_answer.")
        try:
            datetime.strptime((row["reviewed_at"] or "").strip(), "%Y-%m-%d")
        except ValueError:
            raise ValueError(f"Row {number}: reviewed_at must look like 2026-01-31.") from None
        if (case.id, reviewer) in seen:
            raise ValueError(f"Row {number}: {reviewer} already reviewed {case.id}.")
        seen.add((case.id, reviewer))
        rows.append(dict(language=case.language, reviewer=reviewer, verdict=verdict, support=support))
    if not rows:
        raise ValueError("No reviewed rows found.")
    return rows


def human_report(rows):
    judged = [r for r in rows if r["verdict"] != "unsure"]
    for r in judged:
        r["correct"] = r["verdict"] == "correct"
    return dict(schema=1, kind="human", created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                settings=dict(corpus=load("regression").revision, reviewers=len({r["reviewer"] for r in rows}), labels="entered by a person"),
                excluded=dict(unsure=len(rows) - len(judged)),
                human=dict(correct=rate(r["correct"] for r in judged), by_language=_split(judged, "language", LANGUAGES, "correct"),
                           citations_supported=rate(r["support"] == "yes" for r in rows if r["support"] != "none")))
