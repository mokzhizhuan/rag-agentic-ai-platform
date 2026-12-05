
import io
import json
import os

from copy import deepcopy
from contextlib import redirect_stdout
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_frameworks.evaluation.application_capture import (
    run_application_capture,
)

from ai_frameworks.evaluation.dataset_scope import (
    EvaluationScopeError,
    canonical_sha256,
)

from ai_frameworks.langflow_evaluation_test import (
    synthetic_result,
)


CAPTURE = (
    "ai_frameworks.evaluation.application_capture"
)


class ScopedApplicationCaptureTests(SimpleTestCase):

    def setUp(self):

        env_patch = patch.dict(
            os.environ,
            {
                "RAG_CAPTURE_SCOPE":
                    "document-scoped-v1",

                "LANGFLOW_ENABLED": "true",
                "LANGFLOW_BENCHMARK_ENABLED": "true",

                "RAG_CAPTURE_ENGINES": "langflow",
                "RAG_CAPTURE_CASE_IDS": "R02-keycloak",

                "RAG_TOP_K": "2",
                "RAG_MIN_SIMILARITY": "0.15",
            },
        )

        env_patch.start()
        self.addCleanup(env_patch.stop)

        self.scope = [1, 5]

        documents = [
            {
                "filename": "langchain-test.txt",
                "chunk_count": 1,
                "content_sha256": "a" * 64,
            },
            {
                "filename": "llamaindex-integration-test.txt",
                "chunk_count": 1,
                "content_sha256": "b" * 64,
            },
        ]

        fingerprint_input = {
            "dataset_documents": documents,
            "embedding_provider": "ollama",
            "embedding_model": "nomic-embed-text",
        }

        self.metadata = {
            **fingerprint_input,

            "retrieval_scope_profile":
                "document-scoped-v1",

            "scope_document_ids": self.scope,

            "dataset_sha256":
                canonical_sha256(fingerprint_input),
        }

    def execute_capture(self, result=None):

        output = io.StringIO()

        with (
            patch(f"{CAPTURE}.verify_local_configuration"),

            patch(
                f"{CAPTURE}.resolve_owner",
                return_value="synthetic-owner",
            ),

            patch(
                f"{CAPTURE}.resolve_evaluation_scope",
                return_value=(self.scope, self.metadata),
            ),

            patch(
                f"{CAPTURE}._run_benchmark",
                return_value=(
                    synthetic_result()
                    if result is None
                    else result
                ),
            ) as benchmark,

            redirect_stdout(output),
        ):

            run_application_capture()

        records = [
            json.loads(line.split("CAPTURE_JSON:", 1)[1])
            for line in output.getvalue().splitlines()
            if line.startswith("CAPTURE_JSON:")
        ]

        return records, benchmark

    def test_scope_forwarded_to_benchmark(self):

        records, benchmark = self.execute_capture()

        self.assertEqual(len(records), 1)

        self.assertEqual(
            benchmark.call_args.kwargs["document_ids"],
            self.scope,
        )

        self.assertTrue(
            benchmark.call_args.kwargs["capture_context"]
        )

    def test_capture_preserves_scope_metadata(self):

        records, _ = self.execute_capture()

        for key, value in self.metadata.items():

            self.assertEqual(records[0][key], value)

    def test_scope_forwarded_to_all_five_engines(self):

        engines = (
            "custom",
            "langchain",
            "langgraph",
            "llamaindex",
            "langflow",
        )

        with patch.dict(
            os.environ,
            {"RAG_CAPTURE_ENGINES": ",".join(engines)},
        ):

            records, benchmark = self.execute_capture()

        self.assertEqual(len(records), 5)

        self.assertEqual(
            [record["engine"] for record in records],
            list(engines),
        )

        for call in benchmark.call_args_list:

            self.assertEqual(
                call.kwargs["document_ids"],
                self.scope,
            )

            self.assertTrue(
                call.kwargs["capture_context"]
            )

    def test_outside_scope_source_rejected(self):

        result = synthetic_result()

        result["sources"][0]["document_id"] = 999

        with self.assertRaisesRegex(
            RuntimeError,
            "application captures failed",
        ):

            self.execute_capture(result)

    def test_empty_retrieval_stays_empty(self):

        result = synthetic_result()

        result["sources"] = []
        result["retrieved_contexts"] = []
        result["generation_performed"] = False

        result["answer"] = (
            "I could not find enough information "
            "in your uploaded documents to answer that."
        )

        result["metrics"]["retrieved_chunks"] = 0
        result["metrics"]["supplied_chunks"] = 0
        result["metrics"]["valid_citations"] = 0

        records, benchmark = self.execute_capture(result)

        self.assertEqual(records[0]["sources"], [])
        self.assertEqual(records[0]["retrieved_contexts"], [])

        self.assertEqual(
            benchmark.call_args.kwargs["document_ids"],
            self.scope,
        )

    def test_owner_wide_does_not_forward_document_ids(self):

        self.scope = None

        self.metadata.update({
            "retrieval_scope_profile": "owner-wide-v1",
            "scope_document_ids": None,
            "dataset_documents": [],
            "dataset_sha256": None,
        })

        records, benchmark = self.execute_capture()

        self.assertNotIn(
            "document_ids",
            benchmark.call_args.kwargs,
        )

        self.assertEqual(
            records[0]["retrieval_scope_profile"],
            "owner-wide-v1",
        )

    def test_failed_scope_resolution_stops_benchmark(self):

        with (
            patch(f"{CAPTURE}.verify_local_configuration"),

            patch(
                f"{CAPTURE}.resolve_owner",
                return_value="synthetic-owner",
            ),

            patch(
                f"{CAPTURE}.resolve_evaluation_scope",
                side_effect=EvaluationScopeError(
                    "Missing evaluation document."
                ),
            ),

            patch(f"{CAPTURE}._run_benchmark") as benchmark,
        ):

            with self.assertRaises(EvaluationScopeError):

                run_application_capture()

        benchmark.assert_not_called()

    def test_changed_dataset_rejected(self):

        changed = deepcopy(self.metadata)
        changed["dataset_sha256"] = "c" * 64

        output = io.StringIO()

        with (
            patch(f"{CAPTURE}.verify_local_configuration"),

            patch(
                f"{CAPTURE}.resolve_owner",
                return_value="synthetic-owner",
            ),

            patch(
                f"{CAPTURE}.resolve_evaluation_scope",
                side_effect=[
                    (self.scope, self.metadata),
                    (self.scope, changed),
                ],
            ),

            patch(
                f"{CAPTURE}._run_benchmark",
                return_value=synthetic_result(),
            ),

            redirect_stdout(output),
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "application captures failed",
            ):

                run_application_capture()

        self.assertIn(
            "CAPTURE_FAILED:",
            output.getvalue(),
        )

        self.assertNotIn(
            "CAPTURE_JSON:",
            output.getvalue(),
        )

    def test_invalid_top_k_rejected(self):

        with (
            patch.dict(os.environ, {"RAG_TOP_K": "21"}),
            patch(f"{CAPTURE}.verify_local_configuration"),
            patch(f"{CAPTURE}.resolve_owner"),
            patch(f"{CAPTURE}._run_benchmark") as benchmark,
        ):

            with self.assertRaisesRegex(
                ValueError,
                "Invalid capture Top K",
            ):

                run_application_capture()

        benchmark.assert_not_called()

    def test_nonfinite_threshold_rejected(self):

        with (
            patch.dict(
                os.environ,
                {"RAG_MIN_SIMILARITY": "nan"},
            ),

            patch(f"{CAPTURE}.verify_local_configuration"),
            patch(f"{CAPTURE}.resolve_owner"),
            patch(f"{CAPTURE}._run_benchmark") as benchmark,
        ):

            with self.assertRaisesRegex(
                ValueError,
                "Invalid capture similarity threshold",
            ):

                run_application_capture()

        benchmark.assert_not_called()
