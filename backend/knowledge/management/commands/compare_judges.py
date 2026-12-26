"""Operator command: compare local evidence judges on the same fixed lists of candidates. Opened question sets only.

Models that are not installed are reported as pending; nothing is downloaded. "rules" uses no model:
it accepts a statement of the asked kind that is close enough in meaning.
"""
import hashlib
import json
import os
import platform
import time
from collections import Counter, defaultdict
from pathlib import Path
from uuid import uuid4

import requests
from django.core.management.base import BaseCommand, CommandError

from ... import adaptive_agent, ai_search, answer_planner, evidence_reader, evidence_time, ml_search, model_router, reliability
from ...reliability_cases import ABSTAIN
from ...reliability_sets import FOLDER, load
from .calibrate_judge import OPEN_SETS
from .measure_reliability import Command as Measure

RULES, CLOSE, YES = "rules", .85, .5
WORDINGS = dict(open=evidence_reader.PROMPT, strict=evidence_reader.STRICT)


def put(wording, question, facts):
    text = "\n".join("- " + f for f in facts) if wording == "strict" else " ".join(facts)
    return WORDINGS[wording].format(question=evidence_time.timeless(question), facts=text)


def pairs():
    for line in (FOLDER / "judge_pairs.txt").read_text("utf-8").splitlines():
        if line and not line.startswith("#"):
            language, kind, question, text, answer = (part.strip() for part in line.split(" | "))
            yield dict(language=language, kind=kind, question=question, text=text, right=answer == "yes")


def base_url():
    return os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434").rstrip("/")


def installed():
    """{model: digest} of what is already there."""
    reply = requests.get(base_url() + "/api/tags", timeout=10, allow_redirects=False)
    reply.raise_for_status()
    return {m["name"].removesuffix(":latest"): m["digest"][:16] for m in reply.json()["models"]}


def model_memory_mb():
    """What the model server holds now, for all models together."""
    try:
        return round(sum(m.get("size", 0) for m in requests.get(base_url() + "/api/ps", timeout=10, allow_redirects=False).json()["models"]) / 2**20)
    except (requests.RequestException, KeyError, ValueError):
        return None


def judge(model, owner):
    """ask(prompt) -> how likely "yes". The same provider code as a real answer uses."""
    router = model_router.ModelRouter([model_router.Route("judge", model, 1)], model_router.ollama_provider, daily_tokens=10**9)
    return lambda prompt: router.generate(prompt, owner, difficulty=1, limit=1, timeout=60, scored=True)["probability"]


def stage(case, retrieved, chains, picked, final):
    """The first step that loses the answer. ``retrieved``: whether all needed documents were read; ``chains``: which candidates are right."""
    if case.category in ABSTAIN:
        return "correct" if final else "wrong_chain_accepted"
    if final:
        return "correct"
    if not retrieved:
        return "evidence_not_found"
    if not any(chains):
        return "no_valid_chain"
    if picked is None:
        return "valid_chain_rejected"
    return "suppressed_later" if picked else "wrong_chain_accepted"


def errors(rows):
    """rows: (accepted, right). A false acceptance is worse than a false rejection."""
    accepted, wrong = [r for a, r in rows if a], [r for a, r in rows if not r]
    return dict(n=len(rows), false_accepts=sum(a and not r for a, r in rows), negatives=len(wrong),
                false_rejects=sum(r and not a for a, r in rows), positives=len(rows) - len(wrong), accepted=len(accepted))


class Command(BaseCommand):
    help = "Compare local evidence judges on fixed candidates from opened question sets. Downloads nothing."

    def add_arguments(self, parser):
        parser.add_argument("--sets", nargs="+", choices=OPEN_SETS, default=["development4", "development5"])
        parser.add_argument("--judges", nargs="+", default=[RULES, evidence_reader.chat_model()], help='Installed models, or "rules"')
        parser.add_argument("--every", type=int, default=1, help="Use every n-th question, for a quick look")
        parser.add_argument("--trace", action="store_true", help="Also run the current Research path and count the first step that fails")
        parser.add_argument("--save", type=Path)

    def handle(self, sets, judges, every, trace, save, **options):
        if every < 1:
            raise CommandError("--every must be at least 1.")
        there, owner, made = installed(), f"reliability:{uuid4()}", []
        measure, report = Measure(), dict(sets=sets, every=every, prompt_version=hashlib.sha256((evidence_reader.PROMPT + evidence_reader.STRICT).encode()).hexdigest()[:12],
                                          context_tokens=4096, temperature=0, machine=platform.machine(), processors=os.cpu_count(), judges={})
        try:
            lists = [row for name in sets for row in self.lists(name, measure, made, every, trace)]
            for name in judges:
                if name != RULES and name.removesuffix(":latest") not in there:
                    report["judges"][name] = dict(status="pending", reason="not installed")
                    continue
                report["judges"][name] = dict(status="measured", digest=there.get(name.removesuffix(":latest")),
                                              **{w: self.measure(name, owner, lists, w) for w in (WORDINGS if name != RULES else ["none"])})
                self.stderr.write(name)
            if trace:
                report["first_failure"] = dict(Counter(row["stage"] for row in lists))
                report["first_failure_by_language"] = {l: dict(Counter(r["stage"] for r in lists if r["language"] == l)) for l in sorted({r["language"] for r in lists})}
        finally:
            measure.clean([owner, *made])
        text = json.dumps(report, ensure_ascii=False, indent=1)
        if save:
            save.write_text(text + "\n", "utf-8")
        self.stdout.write(text)

    def lists(self, name, measure, made, every, trace):
        """The same candidates for every judge, with labels that no judge sees."""
        questions, owner = load(name), f"reliability:{uuid4()}"
        measure.questions = questions
        made.append(owner)
        documents = {n: measure.add(owner, n, text) for n, text in questions.mine.items()}
        ids, names = list(documents.values()), {v: k for k, v in documents.items()}
        for case in questions.cases[::every]:
            if case.category in ("temporal", "conflict", "two_documents"):
                continue  # Code settles versions and disagreements.
            reader = evidence_reader.Reader(owner, ids)
            reader.add(ml_search.search(case.question, owner, document_ids=ids)["evidence"])
            need, options = reader.candidates(case.question)
            options = options[:evidence_reader.ASKED]

            def right(chain):
                text = reliability._plain(" ".join(evidence_reader.facts(chain)))
                return bool(case.must) and all(m.casefold() in text for m in case.must) and {names[s.row["document_id"]] for s in chain} <= set(case.gold)
            row = dict(id=case.id, language=case.language, answerable=case.category not in ABSTAIN, question=case.question,
                       right=[right(c) for _, c in options], facts=[evidence_reader.facts(c) for _, c in options],
                       near=[(similarity, answer_planner.fits(need, c[-1])) for similarity, c in options],
                       # With the evidence handed over, a miss is the judge's own.
                       gold=[questions.mine[n] for n in case.gold])
            if trace:
                row["stage"] = self.trace(case, owner, ids, documents, names, reader, row["right"], right, questions)
            yield row

    def trace(self, case, owner, ids, documents, names, reader, chains, right, questions):
        picked, choose = [], answer_planner.newest

        def noted(need, chain, options, *more):
            picked.append(right(chain))
            return choose(need, chain, options, *more)
        answer_planner.newest = noted
        try:
            generate, _ = ai_search.generator(case.question, owner, ids)
            result = adaptive_agent.run(case.question, owner, document_ids=ids, research=True, generate=generate)
        finally:
            answer_planner.newest = choose
        from ... import research_chat
        reply = dict(text=research_chat.compose(case.question, result), sources=research_chat.sources(result), first_token_ms=0, total_ms=0, error=None)
        judged = reliability.judge(case, reply, dict({n: -i for i, n in enumerate(questions.others, 1)}, **documents), questions)
        final = judged["correct"] if judged["correct"] is not None else judged["correct_abstention"]
        return stage(case, {documents[g] for g in case.gold} <= {r["document_id"] for r in reader.rows.values()}, chains, picked[-1] if picked else None, final)

    def measure(self, name, owner, lists, wording):
        ask, spent = None if name == RULES else judge(name, owner), []

        def accepts(prompt, similarity=1.0, fits=True):
            if ask is None:
                return similarity if fits else 0.0
            start = time.perf_counter()
            value = ask(prompt)
            spent.append((time.perf_counter() - start) * 1000)
            if value is None:
                raise CommandError(f"{name} does not report probabilities.")
            return value
        least, result, memory = CLOSE if ask is None else YES, {}, 0
        if ask is not None:
            kinds = defaultdict(list)
            for pair in pairs():
                kinds[pair["kind"]].append((accepts(put(wording, pair["question"], [pair["text"]])) >= least, pair["right"]))
            result["pairs"] = {kind: errors(rows) for kind, rows in kinds.items()}
        single, chosen, gold = [], [], []
        for row in lists:
            replies = [accepts(put(wording, row["question"], facts) if ask else "", *near) for facts, near in zip(row["facts"], row["near"])]
            single += [(value >= least, right) for value, right in zip(replies, row["right"])]
            best = max(range(len(replies)), key=replies.__getitem__, default=None)
            accepted = best is not None and replies[best] >= least
            chosen.append(dict(language=row["language"], answerable=row["answerable"], accepted=accepted, right=accepted and row["right"][best], possible=any(row["right"])))
            if ask is not None and row["gold"]:
                gold.append(accepts(put(wording, row["question"], row["gold"])) >= least)
            memory = max(memory, model_memory_mb() or 0) if ask is not None and len(chosen) % 20 == 1 else memory
        result.update(chains=errors(single), questions=self.questions(chosen), by_language={l: self.questions([c for c in chosen if c["language"] == l]) for l in sorted({c["language"] for c in chosen})},
                      evidence_given=dict(accepted=sum(gold), n=len(gold)) if ask is not None else None,
                      latency=reliability.latency(spent) if spent else None, peak_model_memory_mb=memory or None)
        return result

    @staticmethod
    def questions(chosen):
        can, cannot = [c for c in chosen if c["answerable"]], [c for c in chosen if not c["answerable"]]
        return dict(right=sum(c["right"] for c in can), wrong=sum(c["accepted"] and not c["right"] for c in can), answerable=len(can),
                    evidence_missing=sum(not c["possible"] for c in can), false_answers=sum(c["accepted"] for c in cannot), unanswerable=len(cannot))
