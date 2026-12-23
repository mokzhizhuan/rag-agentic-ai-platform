
import json

from unittest.mock import patch

from django.test import SimpleTestCase

from .rag import answer_with_langflow
from .context import NO_EVIDENCE_ANSWER
from .citations import validate_citations


MODULE = "ai_frameworks.langflow.rag"


class LangflowRAGTests(SimpleTestCase):

    def setUp(self):

        self.config_patch = patch(
            f"{MODULE}.get_langflow_config"
        )

        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

        self.retrieval_patch = patch(
            f"{MODULE}.retrieve_passages"
        )

        self.mock_retrieve = self.retrieval_patch.start()
        self.addCleanup(self.retrieval_patch.stop)

        self.generation_patch = patch(
            f"{MODULE}.run_langflow_rag"
        )

        self.mock_generate = self.generation_patch.start()
        self.addCleanup(self.generation_patch.stop)

        # Synthetic passages have no database rows; knowledge.retrieval_security_test
        # covers the real check.
        reauthorize = patch(
            f"{MODULE}.reauthorize_passages",
            side_effect=lambda passages, *args, **kwargs: passages,
        )

        self.mock_reauthorize = reauthorize.start()
        self.addCleanup(reauthorize.stop)

        self.passages = [
            {
                "document_id": 1,
                "filename": "synthetic-test.txt",
                "page": None,
                "chunk_index": 0,
                "similarity": 0.95,
                "text": (
                    "Project Bluebird uses "
                    "PostgreSQL with pgvector."
                ),
            }
        ]

        self.mock_retrieve.return_value = self.passages

        self.mock_generate.return_value = {
            "engine": "langflow",
            "answer": "Uses PostgreSQL with pgvector. [1]",
            "latency_ms": 100.0,
        }

    def test_successful_rag_execution(self):

        result = answer_with_langflow(
            "Which database is used?",
            "owner-a",
        )

        self.assertEqual(result["engine"], "langflow")
        self.assertEqual(result["mode"], "rag")
        self.assertTrue(result["generation_performed"])
        self.assertEqual(len(result["sources"]), 1)

        self.assertTrue(
            result["citations"]["all_citations_valid"]
        )

        self.mock_retrieve.assert_called_once_with(
            "Which database is used?",
            "owner-a",
        )

        self.mock_generate.assert_called_once()

    def test_changed_authorization_skips_generation(self):

        self.mock_reauthorize.side_effect = ValueError(
            "Unable to reauthorize retrieved evidence."
        )

        with self.assertRaises(ValueError):

            answer_with_langflow(
                "Which database is used?",
                "owner-a",
            )

        self.assertEqual(
            self.mock_reauthorize.call_args.args[:2],
            (self.passages, "owner-a"),
        )

        self.mock_generate.assert_not_called()

    def test_no_evidence_skips_generation(self):

        self.mock_retrieve.return_value = []

        result = answer_with_langflow(
            "Which database is used?",
            "owner-a",
        )

        self.assertEqual(
            result["answer"],
            NO_EVIDENCE_ANSWER,
        )

        self.assertEqual(result["sources"], [])

        self.assertFalse(
            result["generation_performed"]
        )

        self.assertIsNone(
            result["metrics"]["generation_ms"]
        )

        self.mock_generate.assert_not_called()

    def test_blank_source_skips_generation(self):

        self.passages[0]["text"] = "   "

        result = answer_with_langflow(
            "Which database is used?",
            "owner-a",
        )

        self.assertFalse(
            result["generation_performed"]
        )

        self.assertEqual(result["sources"], [])
        self.mock_generate.assert_not_called()

    def test_owner_required(self):

        for owner in (None, "", " ", 123):

            with self.subTest(owner=owner):

                with self.assertRaises(ValueError):

                    answer_with_langflow(
                        "Find information.",
                        owner,
                    )

        self.mock_retrieve.assert_not_called()
        self.mock_generate.assert_not_called()

    def test_invalid_question_rejected(self):

        for question in (
            None, "", "a", 123, "x" * 1001
        ):

            with self.subTest(question=question):

                with self.assertRaises(ValueError):

                    answer_with_langflow(
                        question,
                        "owner-a",
                    )

        self.mock_retrieve.assert_not_called()
        self.mock_generate.assert_not_called()

    def test_metadata_not_sent_to_langflow(self):

        answer_with_langflow(
            "Which database is used?",
            "owner-a",
        )

        request_text = (
            self.mock_generate.call_args.args[0]
        )

        payload = json.loads(request_text)

        self.assertNotIn("owner-a", request_text)

        source = payload["source_passages"][0]

        self.assertEqual(
            set(source.keys()),
            {"citation", "text"},
        )

        self.assertNotIn("document_id", source)
        self.assertNotIn("filename", source)

    def test_invalid_model_citation_detected(self):

        self.mock_generate.return_value["answer"] = (
            "Uses PostgreSQL. [9]"
        )

        result = answer_with_langflow(
            "Which database is used?",
            "owner-a",
        )

        self.assertEqual(
            result["citations"]["invalid_indices"],
            [9],
        )

        self.assertFalse(
            result["citations"]["all_citations_valid"]
        )

    def test_missing_citation_detected(self):

        self.mock_generate.return_value["answer"] = (
            "Uses PostgreSQL."
        )

        result = answer_with_langflow(
            "Which database is used?",
            "owner-a",
        )

        self.assertFalse(
            result["citations"]["has_citations"]
        )

    def test_metrics_returned(self):

        result = answer_with_langflow(
            "Which database is used?",
            "owner-a",
        )

        metrics = result["metrics"]

        self.assertGreaterEqual(
            metrics["retrieval_ms"],
            0,
        )

        self.assertGreaterEqual(
            metrics["generation_ms"],
            0,
        )

        self.assertGreaterEqual(
            metrics["total_ms"],
            metrics["generation_ms"],
        )

        self.assertEqual(
            metrics["retrieved_chunks"],
            1,
        )

        self.assertEqual(
            metrics["supplied_chunks"],
            1,
        )


class LangflowCitationTests(SimpleTestCase):

    def setUp(self):
        self.sources = [
            {"citation": 1},
            {"citation": 2},
        ]

    def test_valid_citations(self):

        result = validate_citations(
            "Answer [1] and [2].",
            self.sources,
        )

        self.assertTrue(
            result["all_citations_valid"]
        )

        self.assertEqual(
            result["valid_indices"],
            [1, 2],
        )

    def test_invalid_citation(self):

        result = validate_citations(
            "Answer [3].",
            self.sources,
        )

        self.assertEqual(
            result["invalid_indices"],
            [3],
        )

    def test_mixed_citations(self):

        result = validate_citations(
            "Answer [1] and [9].",
            self.sources,
        )

        self.assertEqual(
            result["valid_indices"],
            [1],
        )

        self.assertEqual(
            result["invalid_indices"],
            [9],
        )

        self.assertFalse(
            result["all_citations_valid"]
        )

    def test_duplicate_citations(self):

        result = validate_citations(
            "Answer [1] and again [1].",
            self.sources,
        )

        self.assertEqual(
            result["cited_indices"],
            [1],
        )

    def test_missing_citations(self):

        result = validate_citations(
            "Answer without references.",
            self.sources,
        )

        self.assertFalse(
            result["has_citations"]
        )

        self.assertFalse(
            result["all_citations_valid"]
        )

    def test_zero_citation_invalid(self):

        result = validate_citations(
            "Answer [0].",
            self.sources,
        )

        self.assertEqual(
            result["invalid_indices"],
            [0],
        )
