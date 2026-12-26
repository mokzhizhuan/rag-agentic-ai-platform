"""Background research on real PostgreSQL. Only the model and the embeddings are fakes."""
import json
import threading
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import TransactionTestCase

from ai_frameworks.langgraph_agent.advanced.admission import AdvancedBusy
from chat.durable_execution import claim_next, process_one
from chat.durable_models import AgentRun
from chat.research_execution import drive_research
from knowledge import model_router
from knowledge.model_router import ModelRouter, Route
from knowledge.models import KnowledgeChunk, KnowledgeDocument, ModelReservation, ModelUsage
from knowledge.research_integration_test import ResearchCase, copy_sentences

QUESTION = "What is the price of SKU-42 and the warranty of SKU-77?"


class WorkerDied(BaseException):
    """Stands in for a killed process: no handler in the application sees it."""


@patch.dict("os.environ", RAG_RESEARCH_READER="0")  # These follow a model call through crashes and cancellation.
class ResearchRunTests(ResearchCase):
    def setUp(self):
        super().setUp()
        self.prompts, self.reply = [], copy_sentences("SGD", "warranty")

        def call(prompt, limit):
            self.prompts.append(prompt)
            text = self.reply(prompt)
            return text, 10, 10
        router = ModelRouter([Route("local", "test", 1)], lambda route: call)
        p = patch.object(model_router, "default_router", return_value=router); p.start(); self.addCleanup(p.stop)
        self.price, self.warranty = self.add("SKU-42 costs SGD 125."), self.add("SKU-77 has a warranty of 24 months.")

    def start(self, **extra):
        return self.client.post("/api/chat/agent-runs/", dict(objective=QUESTION, request_id=str(uuid4()), mode="research", **extra), format="json")

    def get(self, pk):
        return self.client.get(f"/api/chat/agent-runs/{pk}/").data

    def resume(self, pk):
        return self.client.post(f"/api/chat/agent-runs/{pk}/resume/")

    def test_roles_finish_with_checked_sources(self):
        pk = self.start().data["id"]
        self.assertTrue(process_one())
        run = self.get(pk)
        self.assertEqual((run["status"], len(run["sources"])), ("completed", 2))
        roles = [e["node"] for e in run["events"] if "node" in e]
        self.assertEqual([r for i, r in enumerate(roles) if i == 0 or roles[i - 1] != r],
                         ["research_planner", "research_retriever", "research_verifier", "research_writer", "research_verifier"])
        self.assertEqual((ModelUsage.objects.get().calls, AgentRun.objects.get().checkpoint), (1, {}))
        self.assertNotIn("SGD 125", json.dumps(run["events"]) + json.dumps(run["sources"]))

    def test_crash_during_search_continues_from_the_checkpoint(self):
        pk = self.start().data["id"]
        with patch("knowledge.adaptive_agent.build_grounded_prompt", side_effect=WorkerDied), self.assertRaises(WorkerDied):
            drive_research(claim_next())
        saved = AgentRun.objects.get(pk=pk)
        self.assertEqual(saved.status, "running")
        self.assertNotIn("SGD 125", json.dumps(saved.checkpoint))
        with patch("knowledge.adaptive_agent._ml", side_effect=AssertionError("searched again")), \
                patch("knowledge.adaptive_agent._graph", side_effect=AssertionError("searched again")):
            process_one()
        run = self.get(pk)
        self.assertEqual(run["status"], "completed")
        self.assertIn("recovered", [e["status"] for e in run["events"]])

    def test_crash_after_the_model_was_asked_never_pays_twice(self):
        pk = self.start().data["id"]
        good = self.reply

        def die(prompt):
            raise WorkerDied
        self.reply = die
        with self.assertRaises(WorkerDied):
            drive_research(claim_next())
        self.reply = good
        process_one()
        run = self.get(pk)
        self.assertEqual((run["status"], len(self.prompts)), ("completed", 1))
        self.assertIn("SGD 125", run["answer"])       # Checked excerpts, without another model request.
        self.assertEqual(ModelReservation.objects.count(), 1)

    def test_repeated_crashes_stop(self):
        self.start()
        with patch("knowledge.adaptive_agent._plan", side_effect=WorkerDied):
            for _ in range(4):
                with self.assertRaises(WorkerDied):
                    drive_research(claim_next())
        self.assertIsNone(claim_next())
        self.assertEqual(AgentRun.objects.get().status, "interrupted")

    def test_cancel_reaches_the_model_call_then_resume_finishes(self):
        pk = self.start().data["id"]
        good = self.reply

        def cancelled_midway(prompt):
            self.client.post(f"/api/chat/agent-runs/{pk}/cancel/")
            with patch("chat.research_execution.monotonic", return_value=10**9):
                self.assertTrue(model_router.current_call().cancelled())
                model_router.current_call().check()
        self.reply = cancelled_midway
        process_one()
        run = self.get(pk)
        self.assertEqual((run["status"], run["answer"], run["resumable"]), ("cancelled", "", True))
        self.reply = good
        self.assertEqual(self.resume(pk).status_code, 202)
        process_one()
        run = self.get(pk)
        self.assertEqual((run["status"], run["resumable"]), ("completed", False))
        self.assertEqual(self.resume(pk).status_code, 409)

    def interrupted(self):
        """A run stopped right before writing, with its search results saved."""
        pk = self.start().data["id"]
        with patch("knowledge.adaptive_agent.build_grounded_prompt", side_effect=RuntimeError):
            process_one()
        self.assertEqual(self.get(pk)["status"], "interrupted")
        return pk

    def test_deleted_and_changed_sources_are_not_reused(self):
        pk = self.interrupted()
        self.warranty.delete()
        KnowledgeChunk.objects.filter(document=self.price).update(text="SKU-42 costs SGD 140.")
        self.add("SKU-77 has a warranty of 99 months.", name="later.txt")
        self.resume(pk); process_one()
        run = self.get(pk)
        self.assertIn("SGD 140", run["answer"])
        for gone in ("SGD 125", "24 months", "99 months"):  # Later documents do not widen a started run.
            self.assertNotIn(gone, run["answer"])
        KnowledgeDocument.objects.filter(owner_sub="a").delete()
        pk = self.start().data["id"]; process_one()
        self.assertEqual(self.get(pk)["sources"], [])

    def test_other_people_cannot_see_or_resume(self):
        pk = self.interrupted()
        self.login("b")
        for call in (self.client.get(f"/api/chat/agent-runs/{pk}/"), self.resume(pk),
                     self.client.post(f"/api/chat/agent-runs/{pk}/cancel/")):
            self.assertEqual(call.status_code, 404)

    def test_switch_and_policy(self):
        self.assertEqual(self.start(approval_policy="manual").status_code, 400)
        with patch.dict("os.environ", RAG_RESEARCH_MODE="0"):
            self.assertEqual(self.start().status_code, 400)


@patch.dict("os.environ", RAG_RESEARCH_READER="0")
class BacklogTests(TransactionTestCase):
    """More work than workers, with every delivery repeated. Runs outside one transaction, so the locks are real."""
    login, add = ResearchCase.login, ResearchCase.add
    setUp = ResearchCase.setUp

    def test_a_backlog_drains_once_each_in_order_and_stays_private(self):
        people, prompts, busy = [f"person-{n}" for n in range(8)], [], []

        def call(prompt, limit):
            prompts.append(prompt)
            return copy_sentences("SGD")(prompt), 10, 10
        ids = []
        with patch.object(model_router, "default_router", return_value=ModelRouter([Route("local", "test", 1)], lambda route: call)):
            for n, person in enumerate(people):
                self.add(f"SKU-42 costs SGD {500 + n}.", owner=person)
                self.login(person)
                body = dict(objective="What is the price of SKU-42?", request_id=str(uuid4()), mode="research")
                first, again = (self.client.post("/api/chat/agent-runs/", body, format="json") for _ in range(2))
                self.assertEqual(first.data["id"], again.data["id"])
                ids.append(first.data["id"])
            deadline = monotonic() + 60

            def worker():
                try:
                    while monotonic() < deadline and AgentRun.objects.filter(status__in=("queued", "running")).exists():
                        try:
                            process_one() or sleep(.01)
                        except AdvancedBusy:  # One run at a time; the real worker waits in the same way.
                            busy.append(1); sleep(.01)
                finally:
                    connections.close_all()
            threads = [threading.Thread(target=worker) for _ in range(4)]
            [t.start() for t in threads]; [t.join() for t in threads]
        runs = list(AgentRun.objects.order_by("finished_at"))
        self.assertEqual([r.status for r in runs], ["completed"] * 8)
        self.assertEqual([str(r.pk) for r in runs], [str(pk) for pk in ids])   # oldest first
        self.assertEqual((len(prompts), sum(ModelUsage.objects.values_list("calls", flat=True)), ModelReservation.objects.count()), (8, 8, 8))
        self.assertTrue(busy)
        for run in runs:
            self.assertIn(f"SGD {500 + people.index(run.owner_sub)}", run.answer)
            self.assertEqual(run.events.filter(payload__status="running").count(), 1)


class JudgedRunTests(ResearchCase):
    """The same run when a model judges the evidence instead of writing."""
    def setUp(self):
        super().setUp()
        for p in (patch("knowledge.evidence_reader.calibrated", return_value=True), patch("knowledge.evidence_reader.score", side_effect=lambda said, *_: said),
                  patch("chat.research_execution.ai_search.generator", self.generator)):
            p.start(); self.addCleanup(p.stop)
        self.asked, self.ids_used, self.says = [], [], lambda prompt: .9 if "Corbin" in prompt.split("Question")[0] and "41" in prompt else .2
        self.add("Corbin Mill grinds flour for Aldgate Bakery."); self.add("Aldgate Bakery employs 41 people."); self.add("Corbin Mill has 9 windows and Aldgate Bakery bakes there.")
        self.pk = self.client.post("/api/chat/agent-runs/", dict(objective="How many people work for the bakery that gets its flour from Corbin Mill?",
                                                                 request_id=str(uuid4()), mode="research"), format="json").data["id"]

    def generator(self, question, owner, ids, *, request, cancelled):
        def generate(prompt, scored=False):
            assert scored, "nothing may be written"
            self.ids_used.append(request()); self.asked.append(prompt)
            return self.says(prompt)
        return generate, dict(route="local")

    def run_once(self):
        process_one()
        return AgentRun.objects.get(pk=self.pk)

    def test_a_worker_that_dies_while_judging_loses_nothing(self):
        good, seen = self.says, []

        def die_on_the_second(prompt):
            seen.append(prompt)
            if len(seen) == 2:
                raise WorkerDied
            return good(prompt) if good(prompt) < .5 else .5
        self.says = die_on_the_second
        with self.assertRaises(WorkerDied):
            drive_research(claim_next())
        saved = AgentRun.objects.get(pk=self.pk).checkpoint
        self.assertEqual(len(saved["judged"]), 1)
        self.assertNotIn("Aldgate", json.dumps(saved["judged"]))
        self.says, first = good, self.asked[0]
        KnowledgeDocument.objects.filter(chunks__text__contains="windows").delete()
        run = self.run_once()
        self.assertEqual(self.asked.count(first), 1)                       # Kept from before the crash.
        self.assertEqual(len(set(self.ids_used)), len(self.ids_used))      # The ledger sees every question once.
        self.assertIn(run.status, ("completed",))

    def test_a_lost_worker_cannot_write_over_its_successor(self):
        def taken_over(prompt):
            claim_next()          # Another worker finds the run and continues it.
            return .9
        self.says = taken_over
        run = self.run_once()
        self.assertEqual((run.status, run.answer), ("running", ""))
        self.says = lambda prompt: .9 if "41" in prompt else .2
        self.assertEqual(self.run_once().status, "completed")

    def test_a_model_that_is_away_postpones_the_run(self):
        def away(prompt):
            raise RuntimeError("No healthy route")
        good, self.says = self.says, away
        run = self.run_once()
        self.assertEqual((run.status, run.events.last().payload["status"]), ("queued", "retrying"))
        self.assertTrue(self.client.get(f"/api/chat/agent-runs/{self.pk}/").data["retry_at"])
        self.assertFalse(process_one())                                    # Not before its time.
        AgentRun.objects.update(retry_at="2020-01-01T00:00:00Z")
        self.says = good
        run = self.run_once()
        self.assertEqual(run.status, "completed")
        self.assertIn("41 people", run.answer)

    def test_waiting_has_an_end_and_can_be_cancelled(self):
        def away(prompt):
            raise TimeoutError
        self.says = away
        for expected in ("queued", "queued", "queued", "completed"):       # Then the rules answer or refuse without a judge.
            self.assertEqual(self.run_once().status, expected)
            AgentRun.objects.update(retry_at="2020-01-01T00:00:00Z")
        self.assertNotIn("41 people", AgentRun.objects.get().answer)
        self.assertEqual(AgentRun.objects.get().events.filter(payload__status="retrying").count(), 3)

    def test_revoked_access_stops_a_postponed_run(self):
        from core import access
        from core.authentication import TokenUser
        with self.settings(RAG_ACCESS_MODE="enforce"):
            access.admit(TokenUser({"sub": "a", "realm_access": {"roles": ["rag-user"]}}))
            access.revoke("a")
            run = self.run_once()
        self.assertEqual((run.status, run.error_code, self.asked), ("failed", "access_revoked", []))


class RoutedRunTests(JudgedRunTests):
    """A crash, a lost lease, waiting and revoked access, with the evidence route on."""
    def setUp(self):
        self.close = lambda question, texts: [.8 if "41" in t and "Corbin" in t else .5 for t in texts]
        for p in (patch.dict("os.environ", RAG_RESEARCH_ROUTING="1"), patch("knowledge.evidence_routing.likely", side_effect=lambda options, said, n: said[n]),
                  patch("knowledge.evidence_reader.Reader.closest", lambda reader, question, texts: self.close(question, texts))):
            p.start(); self.addCleanup(p.stop)
        super().setUp()

    def test_a_second_embedding_model_that_is_away_postpones_the_run(self):
        from knowledge.retrieval import RetrievalError
        there = self.close

        def away(question, texts):
            raise RetrievalError("The evidence could not be compared.")
        self.close = away
        self.assertEqual(self.run_once().status, "queued")
        AgentRun.objects.update(retry_at="2020-01-01T00:00:00Z")
        self.close = there
        self.assertIn("41 people", self.run_once().answer)

    def test_a_cancelled_run_keeps_nothing(self):
        def cancel(prompt):
            AgentRun.objects.update(cancel_requested=True)
            return .95
        self.says = cancel
        run = self.run_once()
        self.assertEqual((run.status, run.answer, run.sources), ("cancelled", "", []))


class TogetherTests(TransactionTestCase):
    def test_parts_are_searched_at_the_same_time_and_merged_in_order(self):
        from knowledge.adaptive_agent import _together
        together = threading.Barrier(3, timeout=5)

        def search(part):
            together.wait()       # Passes only when all three run at once.
            sleep(.02 * (3 - part))
            return part
        self.assertEqual(_together(search, [1, 2, 3], lambda: False), [1, 2, 3])
        self.assertEqual(_together(search, [1, 2, 3], lambda: True), [])
        with self.assertRaises(ValueError):
            _together(lambda part: (_ for _ in ()).throw(ValueError()), [1, 2], lambda: False)
