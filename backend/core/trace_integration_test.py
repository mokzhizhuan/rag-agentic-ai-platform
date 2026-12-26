"""One ID from the browser's request to the worker, the model ledger, the run history and the log."""
import json
import logging
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError

from chat.durable_execution import process_one
from chat.durable_models import AgentRun
from knowledge import model_router, research_chat
from knowledge.model_router import ModelRouter, Route
from knowledge.models import AiRun, ModelReservation
from knowledge.research_integration_test import ResearchCase, copy_sentences


class TraceTests(ResearchCase):
    def setUp(self):
        super().setUp()
        self.add("To reset SKU-42, hold the red button.")
        router = ModelRouter([Route("local", "test", 1)], lambda route: lambda prompt, limit: (copy_sentences("reset")(prompt), 10, 5))
        p = patch.object(model_router, "default_router", return_value=router); p.start(); self.addCleanup(p.stop)

    def events(self, logged):
        return [json.loads(line.split(":", 2)[2]) for line in logged.output]

    def test_a_background_run_keeps_the_id_of_its_request(self):
        reply = self.client.post("/api/chat/agent-runs/", dict(objective="How do I reset SKU-42?", request_id=str(uuid4()), mode="research"), format="json")
        ident = reply["X-Request-ID"]
        self.client.get("/api/chat/agent-runs/")          # Another request in between has its own.
        with self.assertLogs("rag.operations", logging.INFO) as logged:
            process_one()
        self.assertEqual({AgentRun.objects.get().trace, ModelReservation.objects.get().trace, AiRun.objects.get().trace}, {ident})
        events = self.events(logged)
        self.assertEqual({e["event"]: e["correlation_id"] for e in events if e["event"].startswith("ai.")}, {"ai.model": ident, "ai.run": ident})
        self.assertEqual(next(e for e in events if e["event"] == "ai.model")["tokens"], 15)
        self.assertNotIn("red button", " ".join(logged.output))
        self.assertNotIn("SKU-42", " ".join(logged.output))

    def test_a_streamed_answer_and_a_refusal(self):
        ask = lambda question: self.client.post("/api/chat/ask-stream/", dict(question=question, mode="rag", engine="custom", provider="ollama", retrieval_profile="research"), format="json")
        reply = ask("What is the voltage of SKU-42?")
        b"".join(reply.streaming_content)
        row = AiRun.objects.get()
        self.assertEqual((row.trace, row.reason), (reply["X-Request-ID"], "attribute_missing"))
        self.login("a", "rag-ai-engineer")
        shown = self.client.get("/api/knowledge/ai-metrics/").data["modes"]["assistant"]
        self.assertEqual((shown["reasons"], shown["stopped_after"]), ({"attribute_missing": 1}, {}))

    def test_a_failure_says_after_which_step(self):
        with patch("knowledge.adaptive_agent._best", side_effect=RuntimeError("private text")), self.assertRaises(RuntimeError):
            list(research_chat.stream("How do I reset SKU-42?", "a"))
        self.assertEqual((AiRun.objects.get().status, AiRun.objects.get().reason), ("error", "plan"))

    def test_answers_do_not_depend_on_telemetry(self):
        with patch("knowledge.ai_observability.AiRun.objects.create", side_effect=DatabaseError), \
                patch("core.operational_log.logger.info", side_effect=OSError("disk full")), self.assertLogs("knowledge.ai_observability", logging.WARNING):
            *_, (_, result) = research_chat.stream("How do I reset SKU-42?", "a")
        self.assertIn("red button", result["answer"])
