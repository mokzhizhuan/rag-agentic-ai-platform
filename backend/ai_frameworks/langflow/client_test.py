
from unittest import TestCase
from unittest.mock import patch, Mock
from uuid import UUID

import requests

from .client import run_langflow, extract_answer
from .config import get_langflow_config

from .exceptions import (
    LangflowDisabledError,
    LangflowConfigurationError,
    LangflowAuthenticationError,
    LangflowConnectionError,
    LangflowTimeoutError,
    LangflowResponseError,
)


MODULE = "ai_frameworks.langflow"

TEST_ENV = {
    "LANGFLOW_ENABLED": "true",
    "LANGFLOW_BASE_URL": "http://langflow:7860",
    "LANGFLOW_FLOW_ID":
        "ab8205e7-7253-45e3-b437-87660878a577",
    "LANGFLOW_TIMEOUT_SECONDS": "300",
}

VALID_RESPONSE = {
    "outputs": [
        {
            "outputs": [
                {
                    "results": {
                        "message": {
                            "text": "Mock Langflow answer."
                        }
                    }
                }
            ]
        }
    ]
}


class LangflowClientTests(TestCase):

    def setUp(self):

        self.env_patch = patch.dict(
            "os.environ",
            TEST_ENV,
        )

        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        self.config_key = patch(
            f"{MODULE}.config.get_langflow_api_key",
            return_value="fake-test-key",
        )

        self.config_key.start()
        self.addCleanup(self.config_key.stop)

        self.client_key = patch(
            f"{MODULE}.client.get_langflow_api_key",
            return_value="fake-test-key",
        )

        self.client_key.start()
        self.addCleanup(self.client_key.stop)

        self.http_patch = patch(
            f"{MODULE}.client.requests.post"
        )

        self.mock_post = self.http_patch.start()
        self.addCleanup(self.http_patch.stop)

        self.response = Mock()
        self.response.status_code = 200
        self.response.json.return_value = VALID_RESPONSE

        self.mock_post.return_value = self.response

    def test_successful_execution(self):

        result = run_langflow("Explain RAG.")

        self.assertEqual(
            result["engine"],
            "langflow",
        )

        self.assertEqual(
            result["answer"],
            "Mock Langflow answer.",
        )

        self.assertGreaterEqual(
            result["latency_ms"],
            0,
        )

    def test_correct_url_and_headers(self):

        run_langflow("Explain RAG.")

        args, kwargs = self.mock_post.call_args

        expected_url = (
            TEST_ENV["LANGFLOW_BASE_URL"]
            + "/api/v1/run/"
            + TEST_ENV["LANGFLOW_FLOW_ID"]
        )

        self.assertEqual(args[0], expected_url)

        self.assertEqual(
            kwargs["headers"]["x-api-key"],
            "fake-test-key",
        )

        self.assertEqual(
            kwargs["params"],
            {"stream": "false"},
        )

        self.assertFalse(
            kwargs["allow_redirects"]
        )

        self.assertEqual(
            kwargs["timeout"],
            (10, 300),
        )

    def test_unique_session_ids(self):

        run_langflow("First question.")

        first = self.mock_post.call_args.kwargs[
            "json"
        ]["session_id"]

        run_langflow("Second question.")

        second = self.mock_post.call_args.kwargs[
            "json"
        ]["session_id"]

        self.assertNotEqual(first, second)

        UUID(first)
        UUID(second)

    def test_disabled_integration(self):

        with patch.dict(
            "os.environ",
            {"LANGFLOW_ENABLED": "false"},
        ):
            with self.assertRaises(
                LangflowDisabledError
            ):
                run_langflow("Explain RAG.")

        self.mock_post.assert_not_called()

    def test_invalid_base_url(self):

        with patch.dict(
            "os.environ",
            {
                "LANGFLOW_BASE_URL":
                    "http://unapproved.example"
            },
        ):
            with self.assertRaises(
                LangflowConfigurationError
            ):
                get_langflow_config()

    def test_invalid_flow_id(self):

        with patch.dict(
            "os.environ",
            {"LANGFLOW_FLOW_ID": "invalid-id"},
        ):
            with self.assertRaises(
                LangflowConfigurationError
            ):
                get_langflow_config()

    def test_invalid_timeout(self):

        for value in ("0", "-1", "601", "invalid"):

            with self.subTest(value=value):

                with patch.dict(
                    "os.environ",
                    {"LANGFLOW_TIMEOUT_SECONDS": value},
                ):
                    with self.assertRaises(
                        LangflowConfigurationError
                    ):
                        get_langflow_config()

    def test_missing_api_key(self):

        with patch(
            f"{MODULE}.config.get_langflow_api_key",
            return_value="",
        ):
            with self.assertRaises(
                LangflowConfigurationError
            ):
                run_langflow("Explain RAG.")

        self.mock_post.assert_not_called()

    def test_invalid_questions(self):

        invalid_questions = (
            None,
            123,
            [],
            "",
            " ",
            "a",
            "x" * 1001,
        )

        for question in invalid_questions:

            with self.subTest(question=question):

                with self.assertRaises(ValueError):
                    run_langflow(question)

        self.mock_post.assert_not_called()

    def test_authentication_failure(self):

        for status in (401, 403):

            with self.subTest(status=status):

                self.response.status_code = status

                with self.assertRaises(
                    LangflowAuthenticationError
                ):
                    run_langflow("Explain RAG.")

    def test_connection_failure(self):

        self.mock_post.side_effect = (
            requests.ConnectionError()
        )

        with self.assertRaises(
            LangflowConnectionError
        ):
            run_langflow("Explain RAG.")

    def test_timeout(self):

        self.mock_post.side_effect = requests.Timeout()

        with self.assertRaises(
            LangflowTimeoutError
        ):
            run_langflow("Explain RAG.")

    def test_server_error(self):

        self.response.status_code = 500

        with self.assertRaises(
            LangflowResponseError
        ):
            run_langflow("Explain RAG.")

    def test_redirect_rejected(self):

        self.response.status_code = 302

        with self.assertRaises(
            LangflowResponseError
        ):
            run_langflow("Explain RAG.")

    def test_invalid_json(self):

        self.response.json.side_effect = ValueError()

        with self.assertRaises(
            LangflowResponseError
        ):
            run_langflow("Explain RAG.")

    def test_invalid_response_structure(self):

        for data in ({}, None, {"outputs": []}):

            with self.subTest(data=data):

                with self.assertRaises(
                    LangflowResponseError
                ):
                    extract_answer(data)

    def test_empty_answer(self):

        data = {
            "outputs": [
                {
                    "outputs": [
                        {
                            "results": {
                                "message": {
                                    "text": " "
                                }
                            }
                        }
                    ]
                }
            ]
        }

        with self.assertRaises(
            LangflowResponseError
        ):
            extract_answer(data)

    def test_secret_not_in_result(self):

        result = run_langflow("Explain RAG.")

        self.assertNotIn(
            "fake-test-key",
            str(result),
        )

        self.assertNotIn(
            "api_key",
            result,
        )
