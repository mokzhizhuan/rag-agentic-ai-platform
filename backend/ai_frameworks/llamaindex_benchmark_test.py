
import unittest

from unittest.mock import patch

from ai_frameworks.benchmarks.runner import (
    BENCHMARK_ENGINES,
    DEFAULT_BENCHMARK_ENGINES,
    _run_benchmark,
    run_comparison,
    validate_selection,
)

PASSAGES = [
    {
        "document_id": 5,
        "filename": "test.txt",
        "page": None,
        "chunk_index": 0,
        "text": "TextNode stores text and metadata.",
        "similarity": 0.9,
    }
]


class LlamaIndexBenchmarkTests(unittest.TestCase):

    def setUp(self):
        # Synthetic passages have no database rows.
        reauthorize = patch(
            "ai_frameworks.benchmarks.runner.reauthorize_passages",
            side_effect=lambda passages, *args, **kwargs: passages,
        )
        reauthorize.start()
        self.addCleanup(reauthorize.stop)

    def test_five_engines_registered(self):
        self.assertEqual(
            BENCHMARK_ENGINES,
            (
                "custom",
                "langchain",
                "langgraph",
                "llamaindex",
                "langflow",
            ),
        )

    def test_four_default_engines_registered(self):
        self.assertEqual(
            DEFAULT_BENCHMARK_ENGINES,
            (
                "custom",
                "langchain",
                "langgraph",
                "llamaindex",
            ),
        )

    def test_four_engine_selection(self):
        validate_selection(
            list(DEFAULT_BENCHMARK_ENGINES),
            "normal",
        )

    def test_duplicate_engine_rejected(self):
        with self.assertRaises(ValueError):
            validate_selection(
                ["llamaindex", "llamaindex"],
                "normal",
            )

    def test_invalid_engine_rejected(self):
        with self.assertRaises(ValueError):
            validate_selection(
                ["custom", "unknown"],
                "normal",
            )

    def test_single_engine_rejected(self):
        with self.assertRaises(ValueError):
            validate_selection(
                ["llamaindex"],
                "normal",
            )

    @patch(
        "ai_frameworks.benchmarks.runner."
        "stream_with_engine"
    )
    @patch(
        "ai_frameworks.benchmarks.runner."
        "llamaindex_retrieve_passages"
    )
    def test_llamaindex_benchmark(
        self,
        mocked_retrieve,
        mocked_stream,
    ):
        mocked_retrieve.return_value = PASSAGES
        mocked_stream.return_value = iter(
            ["TextNode stores text", " and metadata. [1]"]
        )

        result = _run_benchmark(
            question="What is TextNode?",
            owner_sub="test-owner",
            engine="llamaindex",
        )

        self.assertEqual(
            result["engine"],
            "llamaindex",
        )

        self.assertTrue(
            result["generation_performed"]
        )

        self.assertEqual(
            result["metrics"]["retrieved_chunks"],
            1,
        )

        self.assertEqual(
            result["metrics"]["valid_citations"],
            1,
        )

        self.assertEqual(
            result["metrics"]["invalid_citations"],
            0,
        )

        self.assertEqual(
            result["answer"],
            "TextNode stores text and metadata. [1]",
        )

        mocked_retrieve.assert_called_once_with(
            "What is TextNode?",
            "test-owner",
        )

        mocked_stream.assert_called_once_with(
            question="What is TextNode?",
            passages=PASSAGES,
            history=[],
            provider_override="ollama",
            memory_context="",
            engine="llamaindex",
        )

    @patch(
        "ai_frameworks.benchmarks.runner."
        "stream_with_engine"
    )
    @patch(
        "ai_frameworks.benchmarks.runner."
        "llamaindex_retrieve_passages"
    )
    def test_empty_retrieval(
        self,
        mocked_retrieve,
        mocked_stream,
    ):
        mocked_retrieve.return_value = []

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "llamaindex",
        )

        self.assertFalse(
            result["generation_performed"]
        )

        self.assertEqual(
            result["metrics"]["retrieved_chunks"],
            0,
        )

        self.assertIsNone(
            result["metrics"]["generation_ms"]
        )

        self.assertIsNone(
            result["metrics"]["first_token_ms"]
        )

        mocked_stream.assert_not_called()

    @patch(
        "ai_frameworks.benchmarks.runner."
        "stream_with_engine"
    )
    @patch(
        "ai_frameworks.benchmarks.runner."
        "llamaindex_retrieve_passages"
    )
    def test_context_capture(
        self,
        mocked_retrieve,
        mocked_stream,
    ):
        mocked_retrieve.return_value = [
            {
                **PASSAGES[0],
                "text": "x" * 1500,
            }
        ]

        mocked_stream.return_value = iter(
            ["Answer [1]"]
        )

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "llamaindex",
            capture_context=True,
        )

        self.assertEqual(
            len(result["retrieved_contexts"][0]),
            1200,
        )

        self.assertEqual(
            len(result["sources"][0]["excerpt"]),
            600,
        )

    @patch(
        "ai_frameworks.benchmarks.runner.run_benchmark"
    )
    def test_default_execution_order(self, mocked_run):

        mocked_run.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        result = run_comparison(
            "Test question",
            "test-owner",
        )

        self.assertEqual(
            result["execution_order"],
            list(DEFAULT_BENCHMARK_ENGINES),
        )

        self.assertEqual(
            len(result["results"]),
            4,
        )

    @patch(
        "ai_frameworks.benchmarks.runner.run_benchmark"
    )
    def test_reverse_execution_order(self, mocked_run):

        mocked_run.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        result = run_comparison(
            "Test question",
            "test-owner",
            order="reverse",
        )

        self.assertEqual(
            result["execution_order"],
            list(reversed(DEFAULT_BENCHMARK_ENGINES)),
        )

    @patch(
        "ai_frameworks.benchmarks.runner.run_benchmark"
    )
    def test_selected_frameworks(self, mocked_run):

        mocked_run.side_effect = (
            lambda q, owner, engine, provider:
            {"engine": engine}
        )

        result = run_comparison(
            "Test question",
            "test-owner",
            engines=["custom", "llamaindex"],
        )

        self.assertEqual(
            result["execution_order"],
            ["custom", "llamaindex"],
        )

        self.assertEqual(
            len(result["results"]),
            2,
        )

    def test_unsupported_provider(self):

        with self.assertRaises(ValueError):
            _run_benchmark(
                "Test question",
                "test-owner",
                "llamaindex",
                provider="openai",
            )
