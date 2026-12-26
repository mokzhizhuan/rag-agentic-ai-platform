from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from core.authentication import TokenUser
from knowledge.retrieval import RetrievalError

from .exceptions import (
    LangflowDisabledError,
    LangflowTimeoutError,
    LangflowResponseError,
)
from core.test_people import ENGINEER, people


MODULE = "ai_frameworks.langflow.rag_views"


@people(database=False)
class LangflowRAGSecurityTests(SimpleTestCase):

    def setUp(self):

        self.client = APIClient()

        self.url = "/api/langflow/rag/"

        self.user = TokenUser({
            "sub": "owner-a",
            "preferred_username": "test-user",
            "realm_access": {
                "roles": [ENGINEER]
            },
        })

        self.env_patch = patch.dict(
            "os.environ",
            {"LANGFLOW_RAG_API_ENABLED": "true"},
        )

        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        self.run_patch = patch(
            f"{MODULE}.answer_with_langflow"
        )

        self.mock_run = self.run_patch.start()
        self.addCleanup(self.run_patch.stop)

        record_patch = patch(f"{MODULE}.record")
        self.mock_record = record_patch.start()
        self.addCleanup(record_patch.stop)

        self.mock_run.return_value = {
            "engine": "langflow",
            "mode": "rag",
            "answer": "Synthetic answer. [1]",
            "sources": [],
        }

    def authenticate(self):

        self.client.force_authenticate(
            user=self.user
        )

    def test_unauthenticated_request(self):

        response = self.client.post(
            self.url,
            {"question": "Find information."},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_invalid_bearer_token(self):

        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer invalid-token"
        )

        response = self.client.post(
            self.url,
            {"question": "Find information."},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_authenticated_owner_forwarded(self):

        self.authenticate()

        response = self.client.post(
            self.url,
            {"question": "Find information."},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.mock_run.assert_called_once_with(
            "Find information.",
            "owner-a",
        )

    def test_second_owner_forwarded(self):

        second_user = TokenUser({
            "sub": "owner-b", "realm_access": {"roles": [ENGINEER]},
            "preferred_username": "second-user",
        })

        self.client.force_authenticate(
            user=second_user
        )

        response = self.client.post(
            self.url,
            {"question": "Find information."},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.mock_run.assert_called_once_with(
            "Find information.",
            "owner-b",
        )

    def test_forbidden_request_fields(self):

        self.authenticate()

        forbidden_fields = {
            "owner_sub": "owner-b",
            "flow_id": "another-flow",
            "base_url": "http://another-host",
            "session_id": "another-session",
            "api_key": "fake-key",
            "provider": "openai",
            "tweaks": {},
            "sources": [],
            "context": "Injected context",
            "source_passages": [],
            "document_id": 999,
        }

        for field, value in forbidden_fields.items():

            with self.subTest(field=field):

                response = self.client.post(
                    self.url,
                    {
                        "question": "Find information.",
                        field: value,
                    },
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_invalid_questions(self):

        self.authenticate()

        for question in (
            None,
            123,
            [],
            "",
            " ",
            "a",
            "x" * 1001,
        ):

            with self.subTest(question=question):

                response = self.client.post(
                    self.url,
                    {"question": question},
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_missing_question(self):

        self.authenticate()

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_invalid_request_body(self):

        self.authenticate()

        response = self.client.post(
            self.url,
            ["Find information."],
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_invalid_owner(self):

        invalid_user = TokenUser({
            "sub": "",
        })

        self.client.force_authenticate(
            user=invalid_user
        )

        response = self.client.post(
            self.url,
            {"question": "Find information."},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_rag_api_disabled(self):

        self.authenticate()

        with patch.dict(
            "os.environ",
            {"LANGFLOW_RAG_API_ENABLED": "false"},
        ):

            response = self.client.post(
                self.url,
                {"question": "Find information."},
                format="json",
            )

        self.assertEqual(response.status_code, 503)
        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()

    def test_langflow_disabled(self):

        self.authenticate()

        self.mock_run.side_effect = (
            LangflowDisabledError()
        )

        response = self.client.post(
            self.url,
            {"question": "Find information."},
            format="json",
        )

        self.assertEqual(response.status_code, 503)

    def test_execution_timeout(self):

        self.authenticate()

        self.mock_run.side_effect = (
            LangflowTimeoutError()
        )

        response = self.client.post(
            self.url,
            {"question": "Find information."},
            format="json",
        )

        self.assertEqual(response.status_code, 504)

    def test_internal_errors_are_hidden(self):

        self.authenticate()

        for error in (
            RetrievalError,
            LangflowResponseError,
            ValueError,
        ):

            with self.subTest(error=error):

                self.mock_run.side_effect = error(
                    "Sensitive internal information."
                )

                response = self.client.post(
                    self.url,
                    {"question": "Find information."},
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    503,
                )

                self.assertNotIn(
                    "Sensitive internal information.",
                    str(response.json()),
                )

    def test_get_method_not_allowed(self):

        self.authenticate()

        response = self.client.get(self.url)

        self.assertIn(response.status_code, (403, 405))
        self.mock_run.assert_not_called()
        self.mock_record.assert_not_called()
