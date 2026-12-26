import json

from unittest.mock import patch, Mock

from django.test import TestCase
from rest_framework.test import APIClient

from core.authentication import TokenUser
from ai_frameworks.observability.models import Execution
from ai_frameworks.langflow.exceptions import LangflowTimeoutError

from knowledge.models import (
    KnowledgeDocument,
    KnowledgeChunk,
)

from ai_frameworks.langflow.context import (
    NO_EVIDENCE_ANSWER,
)
from core.test_people import ENGINEER, people


LANGFLOW = "ai_frameworks.langflow"
RETRIEVAL = "knowledge.retrieval"

BASIC_FLOW_ID = (
    "11111111-1111-4111-8111-111111111111"
)

RAG_FLOW_ID = (
    "22222222-2222-4222-8222-222222222222"
)


@people()
class LangflowRAGIntegrationTests(TestCase):

    def setUp(self):

        self.client = APIClient()

        self.url = "/api/langflow/rag/"

        self.question = "Which database is used?"

        patches = [
            (
                f"{RETRIEVAL}.config",
                ("ollama", "nomic-embed-text"),
            ),
            (
                f"{RETRIEVAL}.embed",
                [[1.0, 0.0, 0.0]],
            ),
            (
                f"{LANGFLOW}.config.get_langflow_api_key",
                "synthetic-test-key",
            ),
            (
                f"{LANGFLOW}.client.get_langflow_api_key",
                "synthetic-test-key",
            ),
        ]

        for target, value in patches:

            patcher = patch(
                target,
                return_value=value,
            )

            mock = patcher.start()
            self.addCleanup(patcher.stop)

            if target == f"{RETRIEVAL}.embed":
                self.mock_embed = mock

        self.env_patch = patch.dict(
            "os.environ",
            {
                "LANGFLOW_ENABLED": "true",
                # Match the model of the indexed fixtures, whatever the default is.
                "OLLAMA_EMBED_MODEL": "nomic-embed-text",
                "LANGFLOW_RAG_API_ENABLED": "true",
                "LANGFLOW_BASE_URL":
                    "http://langflow:7860",
                "LANGFLOW_FLOW_ID": BASIC_FLOW_ID,
                "LANGFLOW_RAG_FLOW_ID": RAG_FLOW_ID,
                "LANGFLOW_TIMEOUT_SECONDS": "300",
                "RAG_TOP_K": "2",
                "RAG_MIN_SIMILARITY": "0.15",
            },
        )

        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        self.http_patch = patch(
            f"{LANGFLOW}.client.requests.post"
        )

        self.mock_post = self.http_patch.start()
        self.addCleanup(self.http_patch.stop)

        self.mock_post.side_effect = (
            self.synthetic_langflow_response
        )

        self.document_a = self.create_document(
            owner="owner-a",
            filename="owner-a-private.txt",
            text="PRIVATE-A: Project uses PostgreSQL.",
            vector=[0.8, 0.6, 0.0],
        )

        self.document_b = self.create_document(
            owner="owner-b",
            filename="owner-b-private.txt",
            text="PRIVATE-B: Project uses MongoDB.",
            vector=[1.0, 0.0, 0.0],
        )

    def create_document(
        self,
        owner,
        filename,
        text,
        vector,
    ):

        document = KnowledgeDocument.objects.create(
            owner_sub=owner,
            filename=filename,
            byte_size=len(text.encode("utf-8")),
            status="ready",
            chunk_count=1,
            embedding_provider="ollama",
            embedding_model="nomic-embed-text",
        )

        KnowledgeChunk.objects.create(
            document=document,
            index=0,
            text=text,
            embedding=vector,
        )

        return document

    def authenticate(self, owner):

        self.client.force_authenticate(
            user=TokenUser({
                "sub": owner, "realm_access": {"roles": [ENGINEER]},
                "preferred_username": owner,
            })
        )

    def synthetic_langflow_response(
        self,
        url,
        **kwargs,
    ):

        request_text = kwargs["json"]["input_value"]

        payload = json.loads(request_text)

        evidence = payload["source_passages"][0]

        answer = (
            f'{evidence["text"]} '
            f'[{evidence["citation"]}]'
        )

        response = Mock()
        response.status_code = 200

        response.json.return_value = {
            "outputs": [
                {
                    "outputs": [
                        {
                            "results": {
                                "message": {
                                    "text": answer
                                }
                            }
                        }
                    ]
                }
            ]
        }

        return response

    def request_rag(self, owner):

        self.authenticate(owner)

        response = self.client.post(
            self.url,
            {"question": self.question},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        return response.json()

    def get_sent_payload(self):

        return self.mock_post.call_args.kwargs["json"]

    def test_owner_a_only_receives_own_document(self):

        result = self.request_rag("owner-a")

        self.assertIn(
            "PostgreSQL",
            result["answer"],
        )

        self.assertNotIn(
            "PRIVATE-B",
            str(result),
        )

        self.assertEqual(len(result["sources"]), 1)

        self.assertEqual(
            result["sources"][0]["document_id"],
            self.document_a.pk,
        )

        payload = self.get_sent_payload()

        self.assertIn(
            "PRIVATE-A",
            payload["input_value"],
        )

        self.assertNotIn(
            "PRIVATE-B",
            payload["input_value"],
        )

    def test_owner_b_only_receives_own_document(self):

        result = self.request_rag("owner-b")

        self.assertIn(
            "MongoDB",
            result["answer"],
        )

        self.assertNotIn(
            "PRIVATE-A",
            str(result),
        )

        self.assertEqual(len(result["sources"]), 1)

        self.assertEqual(
            result["sources"][0]["document_id"],
            self.document_b.pk,
        )

        payload = self.get_sent_payload()

        self.assertIn(
            "PRIVATE-B",
            payload["input_value"],
        )

        self.assertNotIn(
            "PRIVATE-A",
            payload["input_value"],
        )

    def test_owner_without_documents_skips_http(self):

        result = self.request_rag("owner-c")

        self.assertEqual(
            result["answer"],
            NO_EVIDENCE_ANSWER,
        )

        self.assertEqual(result["sources"], [])

        self.assertFalse(
            result["generation_performed"]
        )

        self.mock_embed.assert_not_called()
        self.mock_post.assert_not_called()

    def test_owner_spoofing_rejected(self):

        self.authenticate("owner-a")

        response = self.client.post(
            self.url,
            {
                "question": self.question,
                "owner_sub": "owner-b",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        self.mock_embed.assert_not_called()
        self.mock_post.assert_not_called()

    def test_rag_workflow_selected(self):

        self.request_rag("owner-a")

        url = self.mock_post.call_args.args[0]

        self.assertEqual(
            url,
            "http://langflow:7860/api/v1/run/"
            + RAG_FLOW_ID,
        )

        self.assertNotIn(
            BASIC_FLOW_ID,
            url,
        )

    def test_metadata_not_transmitted(self):

        self.request_rag("owner-a")

        payload = self.get_sent_payload()

        request_text = payload["input_value"]

        data = json.loads(request_text)

        self.assertEqual(
            set(data.keys()),
            {"question", "source_passages"},
        )

        self.assertEqual(
            set(data["source_passages"][0].keys()),
            {"citation", "text"},
        )

        self.assertNotIn(
            "owner-a-private.txt",
            request_text,
        )

        self.assertNotIn(
            "synthetic-test-key",
            request_text,
        )

    def test_sessions_are_unique_across_owners(self):

        self.request_rag("owner-a")

        first_session = (
            self.get_sent_payload()["session_id"]
        )

        self.request_rag("owner-b")

        second_session = (
            self.get_sent_payload()["session_id"]
        )

        self.assertNotEqual(
            first_session,
            second_session,
        )

    def test_citations_match_authorized_sources(self):

        result = self.request_rag("owner-a")

        self.assertTrue(
            result["citations"]["all_citations_valid"]
        )

        self.assertEqual(
            result["citations"]["valid_indices"],
            [1],
        )

        self.assertEqual(
            result["sources"][0]["citation"],
            1,
        )

    def test_disabled_endpoint_skips_retrieval(self):

        self.authenticate("owner-a")

        with patch.dict(
            "os.environ",
            {"LANGFLOW_RAG_API_ENABLED": "false"},
        ):

            response = self.client.post(
                self.url,
                {"question": self.question},
                format="json",
            )

        self.assertEqual(response.status_code, 503)

        self.mock_embed.assert_not_called()
        self.mock_post.assert_not_called()

    def test_observability_success_metadata_and_owner(self):
        self.request_rag("owner-a")
        self.request_rag("owner-b")
        self.assertEqual(Execution.objects.count(), 2)
        for owner in ("owner-a", "owner-b"):
            run = Execution.objects.get(owner_sub=owner, source="chat")
            self.assertEqual(run.metadata["engine"], "langflow")
            self.assertEqual(run.metadata["provider"], "ollama")
            self.assertEqual(run.metadata["status"], "success")
            self.assertEqual(run.metadata["retrieved_chunks"], 1)
            self.assertGreaterEqual(run.metadata["duration_ms"], 0)
            self.assertLessEqual(set(run.metadata), {"engine", "provider", "route", "status", "retrieved_chunks", "duration_ms", "retrieval_ms", "generation_ms"})
            self.assertEqual(run.nodes, [])

    def test_observability_no_evidence(self):
        self.request_rag("owner-c")
        run = Execution.objects.get(owner_sub="owner-c", source="chat")
        self.assertEqual(run.metadata["status"], "success")
        self.assertEqual(run.metadata["retrieved_chunks"], 0)
        self.mock_post.assert_not_called()

    def test_observability_timeout(self):
        self.authenticate("owner-a")
        with patch(f"{LANGFLOW}.rag_views.answer_with_langflow", side_effect=LangflowTimeoutError()):
            response = self.client.post(self.url, {"question": self.question}, format="json")
        self.assertEqual(response.status_code, 504)
        run = Execution.objects.get(owner_sub="owner-a", source="chat")
        self.assertEqual(run.metadata["engine"], "langflow")
        self.assertEqual(run.metadata["status"], "error")

    def test_observability_rejected_request_not_recorded(self):
        self.authenticate("owner-a")
        response = self.client.post(self.url, {"question": self.question, "owner_sub": "owner-b"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Execution.objects.exists())
