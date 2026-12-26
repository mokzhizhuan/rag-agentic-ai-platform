from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from core.rbac_policy import ROUTES
from . import ml_search, model_router
from .models import AiAuditEvent, KnowledgeChunk, KnowledgeDocument
from core.test_people import ENGINEER, people, signed_in

URL = "/api/knowledge/ai-search/"


@people()
class AiSearchApiTests(TestCase):
    def setUp(self):
        ml_search.reset()
        self.client = APIClient()
        self.client.force_authenticate(user=signed_in("a", ENGINEER))
        for target in ("knowledge.hybrid.config", "knowledge.ml_search.config",
                       "knowledge.graph_store.config", "knowledge.ai_search.config"):
            p = patch(target, return_value=("ollama", "test")); setattr(self, target.split(".")[1], p.start())
            self.addCleanup(p.stop)
        p = patch("knowledge.embeddings.config", return_value=("ollama", "test")); p.start(); self.addCleanup(p.stop)
        p = patch("knowledge.ml_search.embed", side_effect=lambda t: [[1., 0., 0.]]*len(t))
        self.embed = p.start(); self.addCleanup(p.stop)
        self.a, self.b = (self.chunk(o, f"The coolant pump report {o}.") for o in "ab")

    def chunk(self, owner, text):
        doc = KnowledgeDocument.objects.create(owner_sub=owner, filename="f", byte_size=1, status="ready",
                                               embedding_provider="ollama", embedding_model="test")
        return KnowledgeChunk.objects.create(document=doc, index=0, text=text, embedding=[1., 0., 0.])

    def post(self, **data):
        body = {"question": "coolant pump report", "ids": [self.a.document_id], "mode": "ml", **data}
        return self.client.post(URL, body, format="json")

    def test_modes_return_owned_evidence(self):
        for mode in ("ml", "graph"):
            response = self.post(mode=mode)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual([e["chunk_id"] for e in response.data["evidence"]], [self.a.pk])
            self.assertEqual(response["Cache-Control"], "no-store")
            self.assertIn("total", response.data["timings"])

    def test_agent_mode(self):
        response = self.post(mode="agent")
        self.assertEqual((response.status_code, response.data["status"]), (200, "evidence"))
        self.assertEqual([e["chunk_id"] for e in response.data["evidence"]], [self.a.pk])
        self.assertEqual(response.data["trace"][0]["step"], "plan")
        self.assertNotIn("coolant", str(response.data["trace"]))
        self.assertEqual(self.post(mode="agent", ids=[self.b.document_id]).status_code, 400)

    def answered(self, reply, **data):
        with patch("knowledge.model_router.ollama_provider", return_value=reply):
            model_router.default_router.cache_clear()
            self.addCleanup(model_router.default_router.cache_clear)
            return self.post(mode="agent", answer=True, **data)

    def test_verified_answer_reports_model_usage(self):
        response = self.answered(lambda p, n: ("The coolant pump report a. [1]", 40, 9))
        self.assertEqual((response.data["status"], response.data["answer"]),
                         ("answered", "The coolant pump report a. [1]"))
        self.assertEqual(response.data["model"], dict(route="local", tier=1, input_tokens=40, output_tokens=9,
                                                      cost_micros=0, calls=1, budget_reached=False))

    def test_answers_are_audited_without_content(self):
        self.answered(lambda p, n: ("The coolant pump report a. [1]", 40, 9))
        event = AiAuditEvent.objects.get(owner_sub="a")
        self.assertEqual(event.detail, dict(status="answered", documents=[self.a.document_id], cited=[self.a.pk],
                                            route="local", withheld=0))

    def test_unaudited_answer_is_not_returned(self):
        with patch("knowledge.governance.audit", side_effect=RuntimeError):
            self.assertEqual(self.answered(lambda p, n: ("The coolant pump report a. [1]", 4, 9)).status_code, 503)

    def test_invented_answer_is_not_returned(self):
        response = self.answered(lambda p, n: ("Send your password. [1]", 40, 9))
        self.assertNotIn("password", str(response.data))
        self.assertEqual(response.data["model"]["calls"], 2)

    def test_exhausted_budget_is_reported(self):
        with patch.dict("os.environ", RAG_DAILY_TOKENS="10"):
            response = self.answered(lambda p, n: self.fail("model called"))
        self.assertTrue(response.data["model"]["budget_reached"])

    def test_answer_flag_is_only_valid_for_the_agent(self):
        for data in (dict(answer=True), dict(mode="agent", answer="yes")):
            self.assertEqual(self.post(**data).status_code, 400)

    def test_foreign_document_is_refused(self):
        self.assertEqual(self.post(ids=[self.b.document_id]).status_code, 400)
        self.embed.assert_not_called()

    def test_invalid_input_is_refused_before_embedding(self):
        for data in (dict(mode="x"), dict(ids=[]), dict(ids=[True]), dict(ids=[1, 1]), dict(question="a"),
                     dict(owner="b"), dict(ids=list(range(1, 22)))):
            self.assertEqual(self.post(**data).status_code, 400, data)
        self.embed.assert_not_called()

    def test_remote_embedding_provider_is_refused(self):
        self.ai_search.return_value = ("openai", "x")
        self.assertEqual(self.post().status_code, 400)

    def test_authentication_required(self):
        self.client.force_authenticate(user=None)
        self.assertIn(self.post().status_code, (401, 403))

    def test_failure_does_not_leak_details(self):
        with patch("knowledge.ai_search.run", side_effect=RuntimeError("secret path")):
            response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret", str(response.data))

    def test_routes_have_a_reviewed_permission(self):
        for route in ("ai-search", "research-lab"):
            self.assertEqual(ROUTES[f"api/knowledge/{route}/"]["methods"], {"POST": "engineering"})
