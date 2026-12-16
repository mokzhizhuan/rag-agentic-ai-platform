
from unittest.mock import patch, Mock
from uuid import UUID

from django.test import SimpleTestCase

from .client import (
    run_langflow,
    run_langflow_rag,
)

from .config import get_langflow_config
from .context import MAX_REQUEST_CHARS
from .exceptions import LangflowConfigurationError


MODULE = "ai_frameworks.langflow"

BASIC_FLOW_ID = (
    "11111111-1111-4111-8111-111111111111"
)

RAG_FLOW_ID = (
    "22222222-2222-4222-8222-222222222222"
)


class LangflowRAGClientTests(SimpleTestCase):

    def setUp(self):

        self.env_patch = patch.dict(
            "os.environ",
            {
                "LANGFLOW_ENABLED": "true",
                "LANGFLOW_BASE_URL":
                    "http://langflow:7860",
                "LANGFLOW_FLOW_ID": BASIC_FLOW_ID,
                "LANGFLOW_RAG_FLOW_ID": RAG_FLOW_ID,
                "LANGFLOW_TIMEOUT_SECONDS": "300",
            },
        )

        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        for target in (
            f"{MODULE}.config.get_langflow_api_key",
            f"{MODULE}.client.get_langflow_api_key",
        ):

            patcher = patch(
                target,
                return_value="synthetic-test-key",
            )

            patcher.start()
            self.addCleanup(patcher.stop)

        self.http_patch = patch(
            f"{MODULE}.client.requests.post"
        )

        self.mock_post = self.http_patch.start()
        self.addCleanup(self.http_patch.stop)

        response = Mock()
        response.status_code = 200

        response.json.return_value = {
            "outputs": [
                {
                    "outputs": [
                        {
                            "results": {
                                "message": {
                                    "text":
                                        "Synthetic answer. [1]"
                                }
                            }
                        }
                    ]
                }
            ]
        }

        self.mock_post.return_value = response

    def test_rag_workflow_configuration(self):

        config = get_langflow_config(rag=True)

        self.assertEqual(
            config.flow_id,
            RAG_FLOW_ID,
        )

    def test_missing_rag_workflow_id(self):

        with patch.dict(
            "os.environ",
            {"LANGFLOW_RAG_FLOW_ID": ""},
        ):

            with self.assertRaises(
                LangflowConfigurationError
            ):

                get_langflow_config(rag=True)

    def test_invalid_rag_workflow_id(self):

        with patch.dict(
            "os.environ",
            {"LANGFLOW_RAG_FLOW_ID": "invalid"},
        ):

            with self.assertRaises(
                LangflowConfigurationError
            ):

                get_langflow_config(rag=True)

    def test_same_workflow_id_rejected(self):

        with patch.dict(
            "os.environ",
            {
                "LANGFLOW_RAG_FLOW_ID":
                    BASIC_FLOW_ID
            },
        ):

            with self.assertRaises(
                LangflowConfigurationError
            ):

                run_langflow_rag("Synthetic context.")

        self.mock_post.assert_not_called()

    def test_rag_request_above_basic_limit(self):

        request_text = "x" * 2000

        run_langflow_rag(request_text)

        self.assertEqual(
            self.mock_post.call_args.kwargs[
                "json"
            ]["input_value"],
            request_text,
        )

    def test_basic_chat_limit_preserved(self):

        with self.assertRaises(ValueError):

            run_langflow("x" * 1001)

        self.mock_post.assert_not_called()

    def test_maximum_rag_request_accepted(self):

        request_text = "x" * MAX_REQUEST_CHARS

        run_langflow_rag(request_text)

        self.mock_post.assert_called_once()

    def test_oversized_rag_request_rejected(self):

        with self.assertRaises(ValueError):

            run_langflow_rag(
                "x" * (MAX_REQUEST_CHARS + 1)
            )

        self.mock_post.assert_not_called()

    def test_invalid_rag_requests(self):

        for request in (
            None, 123, [], "", " ", "a"
        ):

            with self.subTest(request=request):

                with self.assertRaises(ValueError):

                    run_langflow_rag(request)

        self.mock_post.assert_not_called()

    def test_rag_secure_http_configuration(self):

        run_langflow_rag("Synthetic context.")

        args, kwargs = self.mock_post.call_args

        self.assertEqual(
            args[0],
            "http://langflow:7860/api/v1/run/"
            + RAG_FLOW_ID,
        )

        self.assertFalse(
            kwargs["allow_redirects"]
        )

        self.assertEqual(
            kwargs["timeout"],
            (10, 300),
        )

        self.assertEqual(
            kwargs["headers"]["x-api-key"],
            "synthetic-test-key",
        )

        UUID(kwargs["json"]["session_id"])

        self.assertNotIn(
            "api_key",
            kwargs["json"],
        )

    def test_basic_chat_uses_basic_workflow(self):

        run_langflow("Explain RAG.")

        url = self.mock_post.call_args.args[0]

        self.assertEqual(
            url,
            "http://langflow:7860/api/v1/run/"
            + BASIC_FLOW_ID,
        )
