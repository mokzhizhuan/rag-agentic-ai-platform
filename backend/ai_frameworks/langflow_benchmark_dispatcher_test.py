
import os
import unittest

from unittest.mock import patch

from ai_frameworks.benchmarks.runner import (
    BENCHMARK_ENGINES,
    DEFAULT_BENCHMARK_ENGINES,
    _run_benchmark,
    run_comparison,
    validate_selection,
)

from ai_frameworks.langflow.exceptions import (
    LangflowDisabledError,
)


RUNNER = "ai_frameworks.benchmarks.runner"


class LangflowBenchmarkDispatcherTests(
    unittest.TestCase
):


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


    def test_five_engines_registered(self):
        self.assertEqual(
            len(BENCHMARK_ENGINES),
            5,
        )

        self.assertIn(
            "langflow",
            BENCHMARK_ENGINES,
        )

    def test_default_engines_preserved(self):
        self.assertEqual(
            len(DEFAULT_BENCHMARK_ENGINES),
            4,
        )

        self.assertNotIn(
            "langflow",
            DEFAULT_BENCHMARK_ENGINES,
        )

    def test_five_engine_selection(self):
        validate_selection(
            list(BENCHMARK_ENGINES),
            "normal",
        )

    def test_disabled_selection(self):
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

    @patch(f"{RUNNER}.run_langflow_benchmark")
    def test_scoped_langflow_dispatch(self, mocked_langflow):

        mocked_langflow.return_value = {
            "engine": "langflow",
        }

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "langflow",
            capture_context=True,
            document_ids=[123],
        )

        self.assertEqual(
            result["engine"],
            "langflow",
        )

        mocked_langflow.assert_called_once_with(
            "Test question",
            "test-owner",
            "ollama",
            capture_context=True,
            document_ids=[123],
        )

    @patch(f"{RUNNER}.run_langflow_benchmark")
    def test_scope_requires_internal_capture(
        self,
        mocked_langflow,
    ):

        with self.assertRaisesRegex(
            ValueError,
            "internal evaluation capture",
        ):

            _run_benchmark(
                "Test question",
                "test-owner",
                "langflow",
                capture_context=False,
                document_ids=[123],
            )

        mocked_langflow.assert_not_called()


    def test_all_engines_require_internal_scope_capture(self):

        targets = {
            "custom": "custom_retrieve",
            "langchain": "langchain_retrieve_passages",
            "langgraph": "run_langgraph_benchmark",
            "llamaindex": "llamaindex_retrieve_passages",
            "langflow": "run_langflow_benchmark",
        }

        for engine, target in targets.items():

            with self.subTest(engine=engine):

                with patch(
                    f"{RUNNER}.{target}"
                ) as execution:

                    with self.assertRaisesRegex(
                        ValueError,
                        "internal evaluation capture",
                    ):

                        _run_benchmark(
                            "Test question",
                            "test-owner",
                            engine,
                            capture_context=False,
                            document_ids=[123],
                        )

                    execution.assert_not_called()


    @patch(f"{RUNNER}.run_langflow_benchmark")
    def test_empty_scope_forwarded_without_fallback(
        self,
        mocked_langflow,
    ):

        mocked_langflow.side_effect = ValueError(
            "Document scope cannot be empty."
        )

        with self.assertRaises(ValueError):

            _run_benchmark(
                "Test question",
                "test-owner",
                "langflow",
                capture_context=True,
                document_ids=[],
            )

        mocked_langflow.assert_called_once_with(
            "Test question",
            "test-owner",
            "ollama",
            capture_context=True,
            document_ids=[],
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_disabled_comparison_runs_no_engines(
        self,
        mocked_run,
    ):
        with patch.dict(
            os.environ,
            {"LANGFLOW_BENCHMARK_ENABLED": "false"},
        ):
            with self.assertRaises(ValueError):
                run_comparison(
                    "Test question",
                    "test-owner",
                    engines=["custom", "langflow"],
                )

        mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_langflow_benchmark")
    def test_langflow_dispatch(self, mocked_langflow):
        mocked_langflow.return_value = {
            "engine": "langflow",
            "answer": "Synthetic answer [1]",
        }

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "langflow",
        )

        self.assertEqual(
            result["engine"],
            "langflow",
        )

        mocked_langflow.assert_called_once_with(
            "Test question",
            "test-owner",
            "ollama",
            capture_context=False,
        )

    @patch(f"{RUNNER}.run_langflow_benchmark")
    def test_internal_context_forwarding(
        self,
        mocked_langflow,
    ):
        mocked_langflow.return_value = {
            "engine": "langflow",
            "retrieved_contexts": [
                "Synthetic evidence"
            ],
        }

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "langflow",
            capture_context=True,
        )

        self.assertEqual(
            result["retrieved_contexts"],
            ["Synthetic evidence"],
        )

        mocked_langflow.assert_called_once_with(
            "Test question",
            "test-owner",
            "ollama",
            capture_context=True,
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_five_engine_comparison(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        result = run_comparison(
            "Test question",
            "test-owner",
            engines=list(BENCHMARK_ENGINES),
        )

        self.assertEqual(
            result["execution_order"],
            list(BENCHMARK_ENGINES),
        )

        self.assertEqual(
            len(result["results"]),
            5,
        )

        self.assertEqual(
            mocked_run.call_count,
            5,
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_five_engine_reverse_order(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        result = run_comparison(
            "Test question",
            "test-owner",
            engines=list(BENCHMARK_ENGINES),
            order="reverse",
        )

        self.assertEqual(
            result["execution_order"],
            list(reversed(BENCHMARK_ENGINES)),
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_default_comparison_stays_four(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        result = run_comparison(
            "Test question",
            "test-owner",
        )

        self.assertEqual(
            len(result["results"]),
            4,
        )

        self.assertNotIn(
            "langflow",
            result["execution_order"],
        )

    @patch(f"{RUNNER}.run_langflow_benchmark")
    def test_unsupported_provider(
        self,
        mocked_langflow,
    ):
        with self.assertRaises(ValueError):
            _run_benchmark(
                "Test question",
                "test-owner",
                "langflow",
                provider="openai",
            )

        mocked_langflow.assert_not_called()

    @patch(f"{RUNNER}.run_langflow_benchmark")
    def test_missing_owner(
        self,
        mocked_langflow,
    ):
        with self.assertRaises(ValueError):
            _run_benchmark(
                "Test question",
                "",
                "langflow",
            )

        mocked_langflow.assert_not_called()

    def test_direct_disabled_execution(self):
        with patch.dict(
            os.environ,
            {"LANGFLOW_BENCHMARK_ENABLED": "false"},
        ):
            with self.assertRaises(
                LangflowDisabledError
            ):
                _run_benchmark(
                    "Test question",
                    "test-owner",
                    "langflow",
                )
