
import os
import unittest

from unittest.mock import patch

from ai_frameworks.benchmarks.langflow_runner import (
    run_langflow_benchmark,
    is_langflow_benchmark_enabled,
)

from ai_frameworks.langflow.exceptions import (
    LangflowDisabledError,
)

from ai_frameworks.langflow.rag import (
    answer_with_langflow,
)


PASSAGE = {
    "document_id": 5,
    "filename": "synthetic.txt",
    "page": None,
    "chunk_index": 0,
    "similarity": 0.9,
    "text": "TextNode stores text and metadata.",
}


def make_response(
    answer="TextNode stores text and metadata. [1]",
    generated=True,
):
    sources = [
        {
            "citation": 1,
            "document_id": 5,
            "filename": "synthetic.txt",
            "page": None,
            "chunk_index": 0,
            "similarity": 0.9,
            "excerpt": "TextNode stores text and metadata.",
        }
    ] if generated else []

    return {
        "engine": "langflow",
        "provider": "ollama",
        "mode": "rag",
        "answer": answer,
        "sources": sources,
        "generation_performed": generated,
        "metrics": {
            "retrieval_ms": 50.0,
            "generation_ms": 1000.0 if generated else None,
            "total_ms": 1060.0 if generated else 55.0,
            "retrieved_chunks": 1 if generated else 0,
            "supplied_chunks": 1 if generated else 0,
        },
    }


RUNNER = (
    "ai_frameworks.benchmarks.langflow_runner"
)

RAG = (
    "ai_frameworks.langflow.rag"
)


class LangflowBenchmarkTests(unittest.TestCase):

    def setUp(self):

        self.env_patch = patch.dict(
            os.environ,
            {
                "LANGFLOW_ENABLED": "true",
                "LANGFLOW_BENCHMARK_ENABLED": "true",
            },
        )

        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def test_disabled_by_default(self):

        with patch.dict(os.environ):

            os.environ.pop(
                "LANGFLOW_BENCHMARK_ENABLED",
                None,
            )

            self.assertFalse(
                is_langflow_benchmark_enabled()
            )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_disabled_execution(self, mocked_rag):

        with patch.dict(
            os.environ,
            {"LANGFLOW_BENCHMARK_ENABLED": "false"},
        ):

            with self.assertRaises(LangflowDisabledError):

                run_langflow_benchmark(
                    "Test question",
                    "test-owner",
                )

        mocked_rag.assert_not_called()

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_unsupported_provider(self, mocked_rag):

        with self.assertRaises(ValueError):

            run_langflow_benchmark(
                "Test question",
                "test-owner",
                provider="openai",
            )

        mocked_rag.assert_not_called()

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_invalid_owner(self, mocked_rag):

        for owner in ("", " ", None, 123):

            with self.subTest(owner=owner):

                with self.assertRaises(ValueError):

                    run_langflow_benchmark(
                        "Test question",
                        owner,
                    )

        mocked_rag.assert_not_called()

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_successful_benchmark(self, mocked_rag):

        mocked_rag.return_value = make_response()

        result = run_langflow_benchmark(
            "What is TextNode?",
            "test-owner",
        )

        self.assertEqual(
            result["engine"],
            "langflow",
        )

        self.assertEqual(
            result["provider"],
            "ollama",
        )

        self.assertEqual(
            result["model"],
            "llama3.2:latest",
        )

        self.assertTrue(
            result["generation_performed"]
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
            result["sources"][0]["document_id"],
            5,
        )

        mocked_rag.assert_called_once_with(
            "What is TextNode?",
            "test-owner",
            capture_context=False,
        )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_nonstreaming_metrics(self, mocked_rag):

        mocked_rag.return_value = make_response()

        result = run_langflow_benchmark(
            "Test question",
            "test-owner",
        )

        metrics = result["metrics"]

        for key in (
            "first_token_ms",
            "end_to_end_first_token_ms",
            "routing_ms",
            "graph_nodes",
        ):

            self.assertIsNone(metrics[key])

        self.assertEqual(
            metrics["generation_ms"],
            1000.0,
        )

        self.assertEqual(
            metrics["total_ms"],
            1060.0,
        )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_no_evidence(self, mocked_rag):

        mocked_rag.return_value = make_response(
            answer="Information unavailable.",
            generated=False,
        )

        result = run_langflow_benchmark(
            "Unknown question",
            "test-owner",
        )

        self.assertFalse(
            result["generation_performed"]
        )

        self.assertEqual(result["sources"], [])

        self.assertEqual(
            result["metrics"]["retrieved_chunks"],
            0,
        )

        self.assertEqual(
            result["metrics"]["supplied_chunks"],
            0,
        )

        self.assertIsNone(
            result["metrics"]["generation_ms"]
        )

        self.assertIsNone(
            result["metrics"]["citation_validity_rate"]
        )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_retrieved_and_supplied_counts(self, mocked_rag):

        response = make_response(
            answer="Answer [1] [2]"
        )

        # Five passages retrieved, only one supplied.
        response["metrics"]["retrieved_chunks"] = 5
        response["metrics"]["supplied_chunks"] = 1

        mocked_rag.return_value = response

        result = run_langflow_benchmark(
            "Test question",
            "test-owner",
        )

        metrics = result["metrics"]

        self.assertEqual(
            metrics["retrieved_chunks"],
            5,
        )

        self.assertEqual(
            metrics["supplied_chunks"],
            1,
        )

        self.assertEqual(
            metrics["valid_citations"],
            1,
        )

        self.assertEqual(
            metrics["invalid_citations"],
            1,
        )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_similarity_metrics(self, mocked_rag):

        response = make_response()

        response["sources"].append({
            **response["sources"][0],
            "citation": 2,
            "chunk_index": 1,
            "similarity": 0.7,
        })

        response["metrics"]["retrieved_chunks"] = 2
        response["metrics"]["supplied_chunks"] = 2

        mocked_rag.return_value = response

        result = run_langflow_benchmark(
            "Test question",
            "test-owner",
        )

        self.assertEqual(
            result["metrics"]["average_similarity"],
            0.8,
        )

        self.assertEqual(
            result["metrics"]["highest_similarity"],
            0.9,
        )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_context_not_returned_by_default(self, mocked_rag):

        response = make_response()

        response["retrieved_contexts"] = [
            "Internal evaluation text"
        ]

        mocked_rag.return_value = response

        result = run_langflow_benchmark(
            "Test question",
            "test-owner",
        )

        self.assertNotIn(
            "retrieved_contexts",
            result,
        )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_context_capture(self, mocked_rag):

        response = make_response()

        response["retrieved_contexts"] = [
            "x" * 1200
        ]

        mocked_rag.return_value = response

        result = run_langflow_benchmark(
            "Test question",
            "test-owner",
            capture_context=True,
        )

        self.assertEqual(
            len(result["retrieved_contexts"][0]),
            1200,
        )

        mocked_rag.assert_called_once_with(
            "Test question",
            "test-owner",
            capture_context=True,
        )

    @patch(f"{RUNNER}.answer_with_langflow")
    def test_execution_error_propagates(self, mocked_rag):

        mocked_rag.side_effect = RuntimeError(
            "Synthetic execution failure"
        )

        with self.assertRaises(RuntimeError):

            run_langflow_benchmark(
                "Test question",
                "test-owner",
            )


class LangflowContextCaptureTests(unittest.TestCase):

    def setUp(self):

        # Synthetic passages have no database rows.
        reauthorize = patch(
            f"{RAG}.reauthorize_passages",
            side_effect=lambda passages, *args, **kwargs: passages,
        )

        reauthorize.start()
        self.addCleanup(reauthorize.stop)

    @patch(f"{RAG}.run_langflow_rag")
    @patch(f"{RAG}.retrieve_passages")
    @patch(f"{RAG}.get_langflow_config")
    def test_exact_supplied_context(
        self,
        mocked_config,
        mocked_retrieve,
        mocked_generate,
    ):

        mocked_retrieve.return_value = [
            {
                **PASSAGE,
                "text": "x" * 1500,
            }
        ]

        mocked_generate.return_value = {
            "answer": "Answer [1]",
        }

        result = answer_with_langflow(
            "Test question",
            "test-owner",
            capture_context=True,
        )

        self.assertEqual(
            result["retrieved_contexts"],
            ["x" * 1200],
        )

        self.assertEqual(
            len(result["sources"][0]["excerpt"]),
            600,
        )

    @patch(f"{RAG}.run_langflow_rag")
    @patch(f"{RAG}.retrieve_passages")
    @patch(f"{RAG}.get_langflow_config")
    def test_capture_respects_passage_limit(
        self,
        mocked_config,
        mocked_retrieve,
        mocked_generate,
    ):

        mocked_retrieve.return_value = [
            {
                **PASSAGE,
                "chunk_index": i,
                "text": f"Synthetic passage {i}",
            }
            for i in range(6)
        ]

        mocked_generate.return_value = {
            "answer": "Answer [1]",
        }

        result = answer_with_langflow(
            "Test question",
            "test-owner",
            capture_context=True,
        )

        self.assertEqual(
            result["metrics"]["retrieved_chunks"],
            6,
        )

        self.assertEqual(
            result["metrics"]["supplied_chunks"],
            4,
        )

        self.assertEqual(
            result["retrieved_contexts"],
            [
                f"Synthetic passage {i}"
                for i in range(4)
            ],
        )

    @patch(f"{RAG}.run_langflow_rag")
    @patch(f"{RAG}.retrieve_passages")
    @patch(f"{RAG}.get_langflow_config")
    def test_empty_context_capture(
        self,
        mocked_config,
        mocked_retrieve,
        mocked_generate,
    ):

        mocked_retrieve.return_value = []

        result = answer_with_langflow(
            "Test question",
            "test-owner",
            capture_context=True,
        )

        self.assertEqual(
            result["retrieved_contexts"],
            [],
        )

        self.assertFalse(
            result["generation_performed"]
        )

        mocked_generate.assert_not_called()

    @patch(f"{RAG}.run_langflow_rag")
    @patch(f"{RAG}.retrieve_passages")
    @patch(f"{RAG}.get_langflow_config")
    def test_default_chat_privacy(
        self,
        mocked_config,
        mocked_retrieve,
        mocked_generate,
    ):

        mocked_retrieve.return_value = [PASSAGE]

        mocked_generate.return_value = {
            "answer": "Answer [1]",
        }

        result = answer_with_langflow(
            "Test question",
            "test-owner",
        )

        self.assertNotIn(
            "retrieved_contexts",
            result,
        )
