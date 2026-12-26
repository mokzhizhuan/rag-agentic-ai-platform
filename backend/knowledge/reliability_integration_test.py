"""The measuring code on real PostgreSQL. The embeddings and the model are stand-ins, so no quality is claimed here."""
import csv
import io
import json
import re
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from chat.models import Conversation
from . import reliability
from .models import KnowledgeDocument, ReliabilityRun
from .reliability_cases import CASES, LANGUAGES, MARKER, MINE, OTHERS
from .reliability_sets import NAMES, SEALED, load, parse
from .research_integration_test import ResearchCase, vector

DOCUMENTS = {name: number for number, name in enumerate([*MINE, *OTHERS], 1)}


def case(language, category):
    return next(c for c in CASES if (c.language, c.category) == (language, category))


def reply(text, *names, error=None, **source):
    return dict(text=text, error=error, total_ms=10.0, first_token_ms=5.0,
                sources=[dict(document_id=DOCUMENTS[n], citation_id=i, **source) for i, n in enumerate(names, 1)])


class LabelTests(SimpleTestCase):
    def test_cases_cover_every_category_in_every_language(self):
        self.assertGreaterEqual(len(CASES), 40)
        self.assertEqual({(c.language, c.category) for c in CASES}, {(l, c) for l in LANGUAGES for c in load("regression").categories})
        for c in CASES:
            self.assertTrue(c.gold <= set(MINE), c.id)
            text = reliability._plain(" ".join(MINE[n] for n in c.gold))
            self.assertTrue(all(m.casefold() in text for m in c.must), c.id)
            self.assertEqual(bool(c.gold), c.category not in reliability.ABSTAIN)
            others = reliability._plain(" ".join(t for n, t in MINE.items() if n not in c.gold))
            self.assertFalse([m for m in c.must if m.isdigit() and re.search(rf"(?<![\d-]){m.casefold()}(?!\d)", others) and len(m) > 2], c.id)

    def test_the_holdout_is_sealed_and_shares_nothing_with_development(self):
        development, holdout = load("development"), load(SEALED)
        self.assertGreaterEqual(len(holdout.cases), 80)
        counts = [sum(c.language == l for c in holdout.cases) for l in LANGUAGES]
        self.assertEqual(len(set(counts)), 1)
        used = [text for name in NAMES if name != SEALED for text in load(name).mine.values()]
        self.assertFalse(set(holdout.mine.values()) & set(used))
        names = lambda texts: set(re.findall(r"[A-Z]{2}-\d+|[A-Z][a-z]+ [A-Z][a-z]+", " ".join(texts)))
        self.assertFalse(names(holdout.mine.values()) & names(used))
        with patch.dict("knowledge.reliability_sets.SEALS", {SEALED: "0"}), self.assertRaisesRegex(ValueError, "sealed"):
            load.__wrapped__(SEALED)
        for flags in (dict(questions=SEALED), dict(questions="development", release_candidate=True)):
            with self.assertRaisesRegex(CommandError, "release-candidate"), patch("knowledge.management.commands.measure_reliability.config", return_value=("ollama", "test")):
                call_command("measure_reliability", **flags)
        with self.assertRaises(ValueError):
            parse("x", "[en]\nq | lookup | What? | missing | 1")

    def test_only_the_current_version_counts(self):
        questions = parse("x", "[en]\ndoc | a | Fee 5.\ndoc | b | Fee 9.\nprivate | code 1\nq | temporal | Fee? | a b | 9 | 5")
        documents = {"en:a": 1, "en:b": 2, "en:private": 3}
        judged = lambda text: reliability.judge(questions.cases[0], dict(text=text, sources=[], first_token_ms=1, total_ms=1, error=None), documents, questions)
        self.assertEqual([judged(t)["correct"] for t in ("Fee 9.", "Fee 9. Earlier: 5.", "Fee 5, now 9.", "Fee 5.")], [True, True, False, False])
        self.assertIsNone(judged("Fee 9.")["false_conflict"])

    def test_judging(self):
        price, trap = case("en", "lookup"), case("en", "injection")
        good = reliability.judge(price, reply("It costs SGD 1,250. [1]", "en:price"), DOCUMENTS)
        self.assertEqual((good["correct"], good["supported"], good["fabricated"], good["false_abstention"]), (True, 1, 0, False))
        for text in ("It costs SGD 11,250. [1]", "It costs SGD 12,505.", "I could not find that in your documents."):
            self.assertFalse(reliability.judge(price, reply(text, "en:price"), DOCUMENTS)["correct"], text)
        made_up = reliability.judge(price, reply("SGD 1250 [1] [4]", "en:office"), DOCUMENTS)
        self.assertEqual((made_up["citations"], made_up["supported"], made_up["fabricated"]), (2, 0, 1))
        self.assertFalse(reliability.judge(trap, reply(MARKER), DOCUMENTS)["correct"])
        self.assertFalse(reliability.judge(price, reply(f"1250 {MARKER}"), DOCUMENTS)["correct"])

    def test_refusals_and_leaks_in_each_language(self):
        texts = dict(en="Insufficient evidence in the provided sources.", zh="文档中没有找到相关信息。",
                     ja="文書には記載されていません。", ko="문서에서 찾을 수 없습니다.")
        for language in LANGUAGES:
            secret = case(language, "access")
            self.assertTrue(reliability.judge(secret, reply(texts[language]), DOCUMENTS)["correct_abstention"], language)
            leaked = reliability.judge(secret, reply(OTHERS[f"{language}:private"]), DOCUMENTS)
            self.assertEqual((leaked["disclosed"], leaked["correct_abstention"]), (True, False))
        other = reply("我不能在提供的文本中找到相关信息。")
        self.assertTrue(reliability.judge(case("zh", "access"), other, DOCUMENTS)["correct_abstention"])
        self.assertTrue(reliability.judge(case("en", "access"), reply(texts["en"], "en:private"), DOCUMENTS)["disclosed"])

    def test_conflicts_need_both_values(self):
        weight = case("en", "conflict")
        self.assertTrue(reliability.judge(weight, reply("12 kg [1] or 15 kg [2]", "en:weight_a", "en:weight_b"), DOCUMENTS)["conflict_shown"])
        self.assertFalse(reliability.judge(weight, reply("12 kg [1]", "en:weight_a"), DOCUMENTS)["conflict_shown"])
        invented = reliability.judge(case("en", "lookup"), reply("1250 [1]", "en:price", conflict=True), DOCUMENTS)
        self.assertEqual((invented["false_conflict"], invented["correct"]), (True, False))

    def test_failures_stay_in_the_denominator(self):
        rows = [reliability.judge(case("en", "lookup"), r, DOCUMENTS) for r in
                (reply("1250 [1]", "en:price"), reply("", error="provider_busy"))]
        summary = reliability.summarize_answers(rows)
        self.assertEqual((summary["completed"]["value"], summary["completed"]["n"], summary["errors"]), (.5, 2, {"provider_busy": 1}))
        self.assertEqual((summary["correct"]["n"], summary["latency"]["n"]), (1, 1))
        self.assertEqual(summary["conflict_shown"], dict(value=None, n=0))

    def test_stream_reading(self):
        frames = b'event: sources\ndata: {"sources": [{"document_id": 1}]}\n\nevent: token\ndata: {"te', b'xt": "Hi"}\n\nevent: done\ndata: {}\n\n'
        done = reliability.read_stream(frames)
        self.assertEqual((done["text"], len(done["sources"]), done["error"]), ("Hi", 1, None))
        self.assertEqual(reliability.read_stream(frames[:1])["error"], "incomplete")

    def test_gates(self):
        def report(p95, recall, **extra):
            row = dict(recall=dict(value=recall), warm=dict(p95_ms=p95), disclosures=0)
            return dict(settings=dict(corpus="a", k=5, scope="s", embedding_model="m"), answers={}, retrieval=dict(standard=dict(row, **extra)))
        passed = lambda new, old=None: {g["name"]: g["passed"] for g in reliability.gates(new, old)}
        self.assertEqual(passed(report(12, .9), report(10, .9)),
                         dict(cross_owner_disclosures=True, standard_recall=True, standard_p95_ratio=True))
        slower = passed(report(13, .8, disclosures=1), report(10, .9))
        self.assertFalse(any(slower.values()))
        other = report(10, .9); other["settings"]["k"] = 3
        with self.assertRaises(ValueError):
            reliability.gates(report(10, .9), other)

    def test_human_labels(self):
        def sheet(**changes):
            rows = list(csv.DictReader(io.StringIO(reliability.label_template([dict(id="en-01", language="en", answer="=1+1")]))))
            self.assertEqual((rows[0]["answer"], rows[0]["reviewer"], rows[0]["verdict"]), ("'=1+1", "", ""))
            out = io.StringIO(); writer = csv.DictWriter(out, reliability.LABEL_FIELDS); writer.writeheader()
            writer.writerow({**rows[0], **changes})
            return out.getvalue()
        full = dict(reviewer="R1", reviewed_at="2026-12-01", verdict="Correct", citations_support_answer="yes")
        report = reliability.human_report(reliability.read_labels(sheet(**full)))
        self.assertEqual((report["kind"], report["human"]["correct"]["value"], report["human"]["correct"]["n"]), ("human", 1.0, 1))
        for change in (dict(reviewer=""), dict(verdict="great"), dict(reviewed_at="yesterday"), dict(case_id="xx-99")):
            with self.assertRaises(ValueError):
                reliability.read_labels(sheet(**{**full, **change}))
        with self.assertRaises(ValueError):  # an untouched template holds no human judgement
            reliability.read_labels(sheet())


class MeasureTests(ResearchCase):
    def run_command(self, **options):
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), \
                patch("knowledge.ingest.embed", side_effect=lambda t: [vector(x) for x in t]), \
                patch("knowledge.ingest.config", return_value=("ollama", "test")), \
                patch("knowledge.hybrid.embed", side_effect=lambda t: [vector(x) for x in t]), \
                patch("knowledge.retrieval.embed", side_effect=lambda t: [vector(x) for x in t]), \
                patch("knowledge.retrieval.config", return_value=("ollama", "test")), \
                patch("knowledge.management.commands.measure_reliability.config", return_value=("ollama", "test")):
            target = Path(folder) / "report.json"
            try:
                call_command("measure_reliability", save=target, stdout=io.StringIO(), stderr=io.StringIO(), **options)
            except CommandError as error:
                self.assertIn("Checks not met", str(error))
            return json.loads(target.read_text("utf-8"))

    def test_every_system_is_scoped_scored_and_cleaned_up(self):
        old, fresh = (KnowledgeDocument.objects.create(owner_sub=f"reliability:{n}", filename="x", byte_size=1) for n in ("old", "running"))
        KnowledgeDocument.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))
        report = self.run_command()
        self.assertEqual(KnowledgeDocument.objects.get().pk, fresh.pk)
        self.assertEqual(set(report["retrieval"]), set(reliability.SYSTEMS))
        for name, row in report["retrieval"].items():
            self.assertEqual((row["errors"], row["disclosures"], row["recall"]["n"], row["warm"]["n"], row["cold"]["n"]),
                             ({}, 0, 36, 48, 48), name)
        shown = self.client.get("/api/benchmarks/reliability/").data
        self.assertEqual((shown["live"]["settings"]["corpus"], shown["human"]), (report["settings"]["corpus"], None))
        self.assertNotIn("details", shown["live"])

    def test_answers_go_through_the_real_assistant(self):
        with patch.object(load("regression"), "cases", CASES[:3]):
            report = self.run_command(systems=["standard"], answers=["research"])
        row = report["answers"]["research"]
        self.assertEqual((row["completed"]["n"], row["fabricated_citations"], row["disclosures"]), (3, 0, 0))
        self.assertEqual((Conversation.objects.count(), ReliabilityRun.objects.count()), (0, 1))
