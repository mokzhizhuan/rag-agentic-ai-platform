
from unittest.mock import patch

from django.test import SimpleTestCase

from rest_framework.test import APIClient

from core.authentication import TokenUser

from .exceptions import (
    LangflowDisabledError,
    LangflowAuthenticationError,
    LangflowConnectionError,
    LangflowTimeoutError,
    LangflowResponseError,
)
from core.test_people import ENGINEER, people


MODULE = "ai_frameworks.langflow"


@people(database=False)
class LangflowSecurityTests(SimpleTestCase):

    def setUp(self):

        self.client = APIClient()

        self.url = "/api/langflow/run/"

        self.user = TokenUser({
            "sub": "langflow-test-user",
            "preferred_username": "test-user",
            "realm_access": {
                "roles": [ENGINEER]
            },
        })

        self.result = {
            "engine": "langflow",
            "answer": "Mock Langflow answer.",
            "latency_ms": 100.0,
        }

    def authenticate(self):

        self.client.force_authenticate(
            user=self.user
        )

    @patch(f"{MODULE}.views.run_langflow")
    def test_unauthenticated_request(self, mock_run):

        response = self.client.post(
            self.url,
            {"question": "Explain RAG."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            401,
        )

        mock_run.assert_not_called()

    @patch(f"{MODULE}.views.run_langflow")
    def test_invalid_bearer_token(self, mock_run):

        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer invalid-token"
        )

        response = self.client.post(
            self.url,
            {"question": "Explain RAG."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            401,
        )

        mock_run.assert_not_called()

    @patch(f"{MODULE}.views.run_langflow")
    def test_authenticated_request(self, mock_run):

        self.authenticate()

        mock_run.return_value = self.result

        response = self.client.post(
            self.url,
            {"question": "Explain RAG."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.json(),
            self.result,
        )

        mock_run.assert_called_once_with(
            "Explain RAG."
        )

    @patch(f"{MODULE}.views.run_langflow")
    def test_reject_unauthorized_fields(self, mock_run):

        self.authenticate()

        forbidden_fields = {
            "flow_id": "another-flow",
            "base_url": "http://unapproved.example",
            "api_key": "fake-key",
            "session_id": "another-session",
            "owner_sub": "another-user",
            "tweaks": {},
            "provider": "openai",
        }

        for field, value in forbidden_fields.items():

            with self.subTest(field=field):

                response = self.client.post(
                    self.url,
                    {
                        "question": "Explain RAG.",
                        field: value,
                    },
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

        mock_run.assert_not_called()

    @patch(f"{MODULE}.views.run_langflow")
    def test_invalid_questions(self, mock_run):

        self.authenticate()

        questions = (
            None,
            123,
            "",
            " ",
            "a",
            [],
            "x" * 1001,
        )

        for question in questions:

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

        mock_run.assert_not_called()

    @patch(f"{MODULE}.views.run_langflow")
    def test_missing_question(self, mock_run):

        self.authenticate()

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        mock_run.assert_not_called()

    @patch(f"{MODULE}.views.run_langflow")
    def test_invalid_request_body(self, mock_run):

        self.authenticate()

        response = self.client.post(
            self.url,
            ["Explain RAG."],
            format="json",
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        mock_run.assert_not_called()

    @patch(f"{MODULE}.views.run_langflow")
    def test_disabled_feature(self, mock_run):

        self.authenticate()

        mock_run.side_effect = LangflowDisabledError()

        response = self.client.post(
            self.url,
            {"question": "Explain RAG."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            503,
        )

    @patch(f"{MODULE}.views.run_langflow")
    def test_execution_timeout(self, mock_run):

        self.authenticate()

        mock_run.side_effect = LangflowTimeoutError()

        response = self.client.post(
            self.url,
            {"question": "Explain RAG."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            504,
        )

    @patch(f"{MODULE}.views.run_langflow")
    def test_internal_errors_are_hidden(self, mock_run):

        self.authenticate()

        errors = (
            LangflowAuthenticationError,
            LangflowConnectionError,
            LangflowResponseError,
        )

        for error in errors:

            with self.subTest(error=error):

                mock_run.side_effect = error(
                    "Sensitive internal error."
                )

                response = self.client.post(
                    self.url,
                    {"question": "Explain RAG."},
                    format="json",
                )

                self.assertEqual(
                    response.status_code,
                    503,
                )

                self.assertNotIn(
                    "Sensitive internal error.",
                    str(response.json()),
                )

    @patch(f"{MODULE}.views.run_langflow")
    def test_get_method_not_allowed(self, mock_run):

        self.authenticate()

        response = self.client.get(self.url)

        self.assertIn(
            response.status_code,
            (403, 405),
        )

        mock_run.assert_not_called()
