
import os
import io
import json
import hashlib

from contextlib import redirect_stdout
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_frameworks.evaluation.application_capture import (
    ENGINES,
    DEFAULT_ENGINES,
    run_application_capture,
)

from ai_frameworks.evaluation.application_evaluator import (
    load_capture_records,
)

from ai_frameworks.evaluation.quality_evaluator import (
    evaluate_quality_record,
)

from ai_frameworks.evaluation.models import (
    EvaluationResponse,
)

from ai_frameworks.evaluation.management.commands.import_evaluation import (
    ENGINES as IMPORT_ENGINES,
    validate_bundle,
)

from ai_frameworks.evaluation.result_aggregator import (
    PROFILES,
    aggregate_records,
)


CAPTURE = (
    "ai_frameworks.evaluation.application_capture"
)


def synthetic_result():

    context = "Keycloak provides authentication."

    return {
        "engine": "langflow",
        "provider": "ollama",
        "model": "llama3.2:latest",
        "answer": "Keycloak provides authentication. [1]",
        "generation_performed": True,
        "sources": [
            {
                "document_id": 1,
                "filename": "synthetic.txt",
                "chunk_index": 0,
                "similarity": 0.9,
                "excerpt": context,
            }
        ],
        "retrieved_contexts": [context],
        "metrics": {
            "retrieved_chunks": 2,
            "supplied_chunks": 1,
            "retrieval_ms": 50.0,
            "generation_ms": 1000.0,
            "total_ms": 1050.0,
            "first_token_ms": None,
            "valid_citations": 1,
            "invalid_citations": 0,
        },
    }


class LangflowEvaluationTests(SimpleTestCase):

    def setUp(self):

        env = patch.dict(
            os.environ,
            {
                "LANGFLOW_ENABLED": "true",
                "LANGFLOW_BENCHMARK_ENABLED": "true",
                "RAG_CAPTURE_ENGINES": "langflow",
                "RAG_CAPTURE_CASE_IDS": "R02-keycloak",
                "RAG_GENERATION_PROMPT_PROFILE": "grounded-v2",
                "OLLAMA_CHAT_MODEL": "synthetic-model",
                "RAG_TOP_K": "2",
                "RAG_MIN_SIMILARITY": "0.15",
                "RAG_CAPTURE_SCOPE": "owner-wide-v1",
            },
        )

        env.start()

        self.addCleanup(env.stop)

    def capture_record(self):

        output = io.StringIO()

        with (
            patch(f"{CAPTURE}.verify_local_configuration"),
            patch(
                f"{CAPTURE}.resolve_owner",
                return_value="synthetic-owner",
            ),
            patch(
                f"{CAPTURE}._run_benchmark",
                return_value=synthetic_result(),
            ) as benchmark,
            redirect_stdout(output),
        ):

            run_application_capture()

        benchmark.assert_called_once()

        self.assertTrue(
            benchmark.call_args.kwargs["capture_context"]
        )

        self.assertEqual(
            benchmark.call_args.kwargs["owner_sub"],
            "synthetic-owner",
        )

        lines = [
            line.split("CAPTURE_JSON:", 1)[1].strip()
            for line in output.getvalue().splitlines()
            if line.startswith("CAPTURE_JSON:")
        ]

        self.assertEqual(len(lines), 1)

        return json.loads(lines[0])

    def test_five_capture_engines(self):

        self.assertEqual(len(ENGINES), 5)
        self.assertIn("langflow", ENGINES)

    def test_four_default_engines(self):

        self.assertEqual(
            DEFAULT_ENGINES,
            (
                "custom",
                "langchain",
                "langgraph",
                "llamaindex",
            ),
        )

    def test_import_engine_registered(self):

        self.assertIn("langflow", IMPORT_ENGINES)

    def test_model_engine_registered(self):

        field = EvaluationResponse._meta.get_field(
            "engine"
        )

        self.assertIn(
            ("langflow", "Langflow"),
            field.choices,
        )

    def test_disabled_benchmark_rejected(self):

        with (
            patch.dict(
                os.environ,
                {
                    "LANGFLOW_BENCHMARK_ENABLED": "false",
                    "RAG_CAPTURE_ENGINES": "custom,langflow",
                },
            ),
            patch(f"{CAPTURE}.verify_local_configuration"),
            patch(
                f"{CAPTURE}.resolve_owner",
                return_value="synthetic-owner",
            ),
            patch(f"{CAPTURE}._run_benchmark") as benchmark,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Langflow benchmarking is disabled",
            ):

                run_application_capture()

            benchmark.assert_not_called()

    def test_disabled_integration_rejected(self):

        with (
            patch.dict(
                os.environ,
                {"LANGFLOW_ENABLED": "false"},
            ),
            patch(f"{CAPTURE}.verify_local_configuration"),
            patch(
                f"{CAPTURE}.resolve_owner",
                return_value="synthetic-owner",
            ),
            patch(f"{CAPTURE}._run_benchmark") as benchmark,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Langflow integration is disabled",
            ):

                run_application_capture()

            benchmark.assert_not_called()

    def test_capture_model_metadata(self):

        record = self.capture_record()

        self.assertEqual(
            record["model"],
            "llama3.2:latest",
        )

    def test_capture_prompt_profile(self):

        record = self.capture_record()

        self.assertEqual(
            record["prompt_profile"],
            "langflow-workflow-v1",
        )

    def test_exact_context_fingerprint(self):

        record = self.capture_record()

        expected = hashlib.sha256(
            b"Keycloak provides authentication."
        ).hexdigest()

        self.assertEqual(
            record["context_sha256"],
            [expected],
        )

    def test_capture_loader_compatibility(self):

        record = self.capture_record()

        with TemporaryDirectory() as directory:

            path = Path(directory) / "capture.txt"

            path.write_text(
                "CAPTURE_JSON: " + json.dumps(record),
                encoding="utf-8",
            )

            loaded = load_capture_records(path)

        self.assertEqual(loaded, [record])

    def test_quality_accepts_supplied_count(self):

        record = self.capture_record()

        quality = evaluate_quality_record(record)

        self.assertEqual(
            quality["source_count"],
            1,
        )

        metrics = quality["performance_metrics"]

        self.assertEqual(metrics["retrieved_chunks"], 2)
        self.assertEqual(metrics["supplied_chunks"], 1)

        self.assertIsNone(metrics["first_token_ms"])

    def test_invalid_supplied_count_rejected(self):

        record = self.capture_record()

        record["metrics"]["supplied_chunks"] = 2

        with self.assertRaises(ValueError):

            evaluate_quality_record(record)

    def test_supplied_exceeds_retrieved_rejected(self):

        record = self.capture_record()

        record["metrics"]["retrieved_chunks"] = 0

        with self.assertRaises(ValueError):

            evaluate_quality_record(record)

    def test_missing_supplied_count_rejected(self):

        record = self.capture_record()

        record["metrics"].pop("supplied_chunks")

        with self.assertRaises(ValueError):

            evaluate_quality_record(record)

    def test_legacy_engine_validation_preserved(self):

        record = self.capture_record()

        record["engine"] = "llamaindex"
        record["metrics"].pop("supplied_chunks")

        with self.assertRaises(ValueError):

            evaluate_quality_record(record)

        record["metrics"]["retrieved_chunks"] = 1

        result = evaluate_quality_record(record)

        self.assertEqual(result["source_count"], 1)


    def test_bundle_import_validation(self):

        from copy import deepcopy

        record = self.capture_record()

        quality = evaluate_quality_record(record)

        identity_fields = (
            "case_id",
            "engine",
            "prompt_profile",
            "generation_model",
            "top_k",
            "threshold",
            "captured_at",
            "context_sha256",
        )

        identity = {
            key: quality[key]
            for key in identity_fields
        }

        metric_rows = [
            {
                **identity,

                "retrieval_metadata": deepcopy(
                    quality["retrieval_metadata"]
                ),

                "metric": name,
                "metric_profile": profile,
                "judge_model": "qwen2.5:3b",

                "embedding_model": (
                    "nomic-embed-text"
                    if name == "answer_relevancy"
                    else None
                ),

                "strictness": (
                    3 if name == "answer_relevancy"
                    else None
                ),

                "score": 0.8,
                "status": "success",
            }
            for name, profile in PROFILES.items()
        ]

        bundle = aggregate_records(
            [quality],
            metric_rows,
        )

        responses = validate_bundle(bundle)

        self.assertEqual(len(responses), 1)

        self.assertEqual(
            responses[0]["engine"],
            "langflow",
        )

        self.assertEqual(bundle["metric_count"], 5)

        self.assertEqual(
            responses[0]["retrieval_metadata"],
            quality["retrieval_metadata"],
        )

        self.assertNotIn(
            "retrieved_contexts",
            responses[0],
        )
