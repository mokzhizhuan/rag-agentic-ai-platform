
import os

from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from rest_framework.test import (
    APIRequestFactory,
    force_authenticate,
)

from ai_frameworks.benchmarks.runner import (
    validate_selection,
    run_comparison,
    DEFAULT_BENCHMARK_ENGINES,
    BENCHMARK_ENGINES,
)

from ai_frameworks.benchmarks.langflow_runner import (
    run_langflow_benchmark,
    is_langflow_benchmark_enabled,
)

from ai_frameworks.benchmarks.views import (
    compare_frameworks,
)

from ai_frameworks.langflow.config import (
    is_langflow_enabled,
)

from ai_frameworks.langflow.exceptions import (
    LangflowDisabledError,
)
from core.test_people import ENGINEER, people


RUNNER = "ai_frameworks.benchmarks.runner"

ADAPTER = "ai_frameworks.benchmarks.langflow_runner"


@people(database=False)
class LangflowPreflightTests(SimpleTestCase):

    def setUp(self):

        env_patch = patch.dict(
            os.environ,
            {
                "LANGFLOW_ENABLED": "true",
                "LANGFLOW_BENCHMARK_ENABLED": "true",
                "LANGFLOW_RAG_API_ENABLED": "false",
            },
        )

        env_patch.start()

        self.addCleanup(env_patch.stop)

    def test_both_flags_enabled(self):

        validate_selection(
            ["custom", "langflow"],
            "normal",
        )

    def test_integration_disabled(self):

        with patch.dict(
            os.environ,
            {"LANGFLOW_ENABLED": "false"},
        ):

            with self.assertRaisesRegex(
                ValueError,
                "Langflow integration is disabled",
            ):

                validate_selection(
                    ["custom", "langflow"],
                    "normal",
                )

    def test_benchmark_disabled(self):

        with patch.dict(
            os.environ,
            {"LANGFLOW_BENCHMARK_ENABLED": "false"},
        ):

            with self.assertRaisesRegex(
                ValueError,
                "Langflow benchmarking is disabled",
            ):

                validate_selection(
                    ["custom", "langflow"],
                    "normal",
                )

    def test_missing_integration_flag_defaults_false(self):

        with patch.dict(os.environ):

            os.environ.pop(
                "LANGFLOW_ENABLED",
                None,
            )

            self.assertFalse(
                is_langflow_enabled()
            )

            with self.assertRaises(ValueError):

                validate_selection(
                    ["custom", "langflow"],
                    "normal",
                )

    def test_missing_benchmark_flag_defaults_false(self):

        with patch.dict(os.environ):

            os.environ.pop(
                "LANGFLOW_BENCHMARK_ENABLED",
                None,
            )

            self.assertFalse(
                is_langflow_benchmark_enabled()
            )

            with self.assertRaises(ValueError):

                validate_selection(
                    ["custom", "langflow"],
                    "normal",
                )

    @patch(f"{RUNNER}.run_benchmark")
    def test_disabled_integration_runs_no_engines(
        self,
        execute,
    ):

        with patch.dict(
            os.environ,
            {"LANGFLOW_ENABLED": "false"},
        ):

            for order in (
                "normal",
                "reverse",
                "random",
            ):

                with self.subTest(order=order):

                    with self.assertRaises(ValueError):

                        run_comparison(
                            "Test question",
                            "test-owner",
                            engines=[
                                "custom",
                                "langflow",
                            ],
                            order=order,
                        )

        execute.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_default_four_engines_work_when_disabled(
        self,
        execute,
    ):

        execute.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        with patch.dict(
            os.environ,
            {
                "LANGFLOW_ENABLED": "false",
                "LANGFLOW_BENCHMARK_ENABLED": "false",
            },
        ):

            result = run_comparison(
                "Test question",
                "test-owner",
            )

        self.assertEqual(
            result["execution_order"],
            list(DEFAULT_BENCHMARK_ENGINES),
        )

        self.assertEqual(execute.call_count, 4)

    @patch(f"{RUNNER}.run_benchmark")
    def test_five_engines_work_without_public_rag_api(
        self,
        execute,
    ):

        execute.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        result = run_comparison(
            "Test question",
            "test-owner",
            engines=list(BENCHMARK_ENGINES),
        )

        self.assertEqual(execute.call_count, 5)

        self.assertEqual(
            result["execution_order"],
            list(BENCHMARK_ENGINES),
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_api_rejects_disabled_integration(
        self,
        execute,
    ):

        factory = APIRequestFactory()

        request = factory.post(
            "/api/benchmarks/compare/",
            {
                "question": "Test question",
                "engines": ["custom", "langflow"],
            },
            format="json",
        )

        force_authenticate(
            request,
            user=SimpleNamespace(
                sub="test-owner",
                is_authenticated=True, roles=[ENGINEER],
            ),
        )

        with patch.dict(
            os.environ,
            {"LANGFLOW_ENABLED": "false"},
        ):

            response = compare_frameworks(request)

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            response.data["detail"],
            "Langflow integration is disabled.",
        )

        execute.assert_not_called()

    @patch(f"{ADAPTER}.answer_with_langflow")
    def test_direct_adapter_rejects_disabled_integration(
        self,
        answer,
    ):

        with patch.dict(
            os.environ,
            {"LANGFLOW_ENABLED": "false"},
        ):

            with self.assertRaisesRegex(
                LangflowDisabledError,
                "Langflow integration is disabled",
            ):

                run_langflow_benchmark(
                    "Test question",
                    "test-owner",
                )

        answer.assert_not_called()

    @patch(f"{ADAPTER}.answer_with_langflow")
    def test_direct_adapter_rejects_disabled_benchmark(
        self,
        answer,
    ):

        with patch.dict(
            os.environ,
            {"LANGFLOW_BENCHMARK_ENABLED": "false"},
        ):

            with self.assertRaises(
                LangflowDisabledError
            ):

                run_langflow_benchmark(
                    "Test question",
                    "test-owner",
                )

        answer.assert_not_called()

    @patch(f"{ADAPTER}.answer_with_langflow")
    def test_direct_scope_requires_capture(self, answer):

        with self.assertRaisesRegex(
            ValueError,
            "internal evaluation capture",
        ):

            run_langflow_benchmark(
                "Test question",
                "test-owner",
                document_ids=[2, 5],
            )

        answer.assert_not_called()

    @patch(f"{ADAPTER}.answer_with_langflow")
    def test_empty_scope_cannot_bypass_guard(
        self,
        answer,
    ):

        with self.assertRaises(ValueError):

            run_langflow_benchmark(
                "Test question",
                "test-owner",
                document_ids=[],
                capture_context=False,
            )

        answer.assert_not_called()

    @patch(f"{ADAPTER}.answer_with_langflow")
    def test_direct_scoped_capture_forwarded(
        self,
        answer,
    ):

        answer.return_value = {
            "answer": "No evidence found.",
            "sources": [],
            "generation_performed": False,
            "retrieved_contexts": [],
            "metrics": {
                "retrieval_ms": 10,
                "generation_ms": None,
                "total_ms": 12,
                "retrieved_chunks": 0,
                "supplied_chunks": 0,
            },
        }

        result = run_langflow_benchmark(
            "Test question",
            "test-owner",
            capture_context=True,
            document_ids=[2, 5],
        )

        answer.assert_called_once_with(
            "Test question",
            "test-owner",
            capture_context=True,
            document_ids=[2, 5],
        )

        self.assertEqual(
            result["retrieved_contexts"],
            [],
        )

    @patch(f"{ADAPTER}.answer_with_langflow")
    def test_default_adapter_has_no_internal_context(
        self,
        answer,
    ):

        answer.return_value = {
            "answer": "No evidence found.",
            "sources": [],
            "generation_performed": False,
            "metrics": {
                "retrieval_ms": 10,
                "generation_ms": None,
                "total_ms": 12,
                "retrieved_chunks": 0,
                "supplied_chunks": 0,
            },
        }

        result = run_langflow_benchmark(
            "Test question",
            "test-owner",
        )

        answer.assert_called_once_with(
            "Test question",
            "test-owner",
            capture_context=False,
        )

        self.assertNotIn(
            "retrieved_contexts",
            result,
        )
