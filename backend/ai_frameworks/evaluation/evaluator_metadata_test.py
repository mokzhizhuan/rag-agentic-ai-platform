
import asyncio
import json
import os

from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_frameworks.evaluation.application_evaluator import (
    evaluate_application,
)

from ai_frameworks.evaluation.scope_metadata import (
    legacy_metadata,
)

from ai_frameworks.evaluation.scope_metadata_test import (
    controlled_metadata,
    synthetic_capture,
)


EVALUATOR = (
    "ai_frameworks.evaluation.application_evaluator"
)

RETRY = (
    "ai_frameworks.evaluation.evaluation_retry"
    ".evaluate_with_retry"
)

ANSWER_METRICS = (
    "ai_frameworks.evaluation.answer_metrics"
    ".build_answer_metrics"
)

METRICS = (
    "context_precision",
    "context_recall",
    "faithfulness",
    "factual_correctness",
    "answer_relevancy",
)


class EvaluatorMetadataTests(SimpleTestCase):

    def execute_evaluation(
        self,
        record,
        metric_name,
        score=0.8,
        error=None,
    ):

        output = StringIO()

        with TemporaryDirectory() as directory:

            path = Path(directory) / "capture.txt"

            path.write_text(
                "CAPTURE_JSON: "
                + json.dumps(record)
                + "\n",
                encoding="utf-8",
            )

            with ExitStack() as stack:

                stack.enter_context(
                    patch.dict(
                        os.environ,
                        {
                            "RAG_ANSWER_METRIC_PROFILE":
                                "local-unified-id-v2",

                            "RAG_EVALUATION_RETRY":
                                "false",

                            "RAG_EVALUATION_DEBUG":
                                "false",
                        },
                    )
                )

                stack.enter_context(
                    patch(
                        f"{EVALUATOR}.OLLAMA_BASE_URL",
                        "http://host.docker.internal:11434/v1",
                    )
                )

                stack.enter_context(
                    patch(
                        f"{EVALUATOR}.JUDGE_MODEL",
                        "qwen2.5:3b",
                    )
                )

                stack.enter_context(
                    patch(
                        f"{EVALUATOR}.EMBEDDING_MODEL",
                        "nomic-embed-text",
                    )
                )

                client = stack.enter_context(
                    patch("openai.AsyncOpenAI")
                )

                stack.enter_context(
                    patch("ragas.llms.llm_factory")
                )

                stack.enter_context(
                    patch(
                        "ragas.metrics.collections.ContextPrecision"
                    )
                )

                stack.enter_context(
                    patch(
                        "ragas.metrics.collections.ContextRecall"
                    )
                )

                stack.enter_context(
                    patch(
                        "ragas.metrics.collections.AnswerRelevancy"
                    )
                )

                stack.enter_context(
                    patch(
                        "ragas.embeddings.base.embedding_factory"
                    )
                )

                stack.enter_context(
                    patch(ANSWER_METRICS)
                )

                execute = stack.enter_context(
                    patch(RETRY)
                )

                execute.return_value = SimpleNamespace(
                    value=score
                )

                if error is not None:
                    execute.side_effect = error

                failure = None

                with redirect_stdout(output):

                    try:

                        asyncio.run(
                            evaluate_application(
                                path,
                                metric_name,
                            )
                        )

                    except RuntimeError as exc:

                        failure = exc

                result_lines = [
                    line
                    for line in output.getvalue().splitlines()
                    if line.startswith("EVALUATION_JSON:")
                ]

                self.assertEqual(
                    len(result_lines),
                    1,
                    output.getvalue(),
                )

                result = json.loads(
                    result_lines[0].split(
                        "EVALUATION_JSON:",
                        1,
                    )[1]
                )

                client.assert_called_once()

                self.assertEqual(
                    client.call_args.kwargs["base_url"],
                    "http://host.docker.internal:11434/v1",
                )

                return result, execute, failure

    def test_all_five_metrics_preserve_scope(self):

        for metric_name in METRICS:

            with self.subTest(metric=metric_name):

                record = synthetic_capture()

                result, execute, failure = (
                    self.execute_evaluation(
                        record,
                        metric_name,
                    )
                )

                self.assertIsNone(failure)

                execute.assert_awaited_once()

                self.assertEqual(
                    result["status"],
                    "success",
                )

                self.assertEqual(
                    result["metric"],
                    metric_name,
                )

                self.assertEqual(
                    result["score"],
                    0.8,
                )

                self.assertEqual(
                    result["retrieval_metadata"],
                    controlled_metadata(),
                )

                self.assertEqual(
                    result["context_sha256"],
                    record["context_sha256"],
                )

                self.assertEqual(
                    result["captured_at"],
                    record["captured_at"],
                )

    def test_langflow_metadata_preserved(self):

        record = synthetic_capture()

        record["engine"] = "langflow"

        record["model"] = "llama3.2:latest"

        record["prompt_profile"] = (
            "langflow-workflow-v1"
        )

        result, execute, failure = (
            self.execute_evaluation(
                record,
                "context_precision",
            )
        )

        self.assertIsNone(failure)

        self.assertEqual(
            result["engine"],
            "langflow",
        )

        self.assertEqual(
            result["generation_model"],
            "llama3.2:latest",
        )

        self.assertEqual(
            result["prompt_profile"],
            "langflow-workflow-v1",
        )

        self.assertEqual(
            result["retrieval_metadata"],
            controlled_metadata(),
        )

        execute.assert_awaited_once()

    def test_legacy_metadata_preserved(self):

        record = synthetic_capture()

        for field in controlled_metadata():
            record.pop(field)

        result, _, failure = (
            self.execute_evaluation(
                record,
                "context_precision",
            )
        )

        self.assertIsNone(failure)

        self.assertEqual(
            result["retrieval_metadata"],
            legacy_metadata(),
        )

    def test_owner_wide_metadata_preserved(self):

        record = synthetic_capture()

        metadata = {
            "retrieval_scope_profile":
                "owner-wide-v1",

            "embedding_provider": "ollama",

            "embedding_model": "nomic-embed-text",

            "scope_document_ids": None,

            "dataset_documents": [],

            "dataset_sha256": None,
        }

        record.update(metadata)

        result, _, failure = (
            self.execute_evaluation(
                record,
                "context_precision",
            )
        )

        self.assertIsNone(failure)

        self.assertEqual(
            result["retrieval_metadata"],
            metadata,
        )

    def test_unanswerable_case_preserves_metadata(self):

        record = synthetic_capture()

        record["answerable"] = False

        for metric_name in METRICS:

            with self.subTest(metric=metric_name):

                result, execute, failure = (
                    self.execute_evaluation(
                        record,
                        metric_name,
                    )
                )

                self.assertIsNone(failure)

                execute.assert_not_called()

                self.assertEqual(
                    result["status"],
                    "not_applicable",
                )

                self.assertIsNone(result["score"])

                self.assertEqual(
                    result["retrieval_metadata"],
                    controlled_metadata(),
                )

    def test_empty_retrieval_preserves_metadata(self):

        record = synthetic_capture()

        record["sources"] = []

        record["retrieved_contexts"] = []

        record["context_sha256"] = []

        record["context_characters"] = 0

        result, execute, failure = (
            self.execute_evaluation(
                record,
                "context_recall",
            )
        )

        self.assertIsNone(failure)

        execute.assert_not_called()

        self.assertEqual(
            result["status"],
            "success",
        )

        self.assertEqual(result["score"], 0.0)

        self.assertEqual(
            result["score_origin"],
            "deterministic-empty-retrieval",
        )

        self.assertEqual(
            result["retrieval_metadata"],
            controlled_metadata(),
        )

    def test_undefined_score_preserves_metadata(self):

        result, execute, failure = (
            self.execute_evaluation(
                synthetic_capture(),
                "faithfulness",
                score=float("nan"),
            )
        )

        self.assertIsNone(failure)

        execute.assert_awaited_once()

        self.assertEqual(
            result["status"],
            "undefined",
        )

        self.assertIsNone(result["score"])

        self.assertEqual(
            result["retrieval_metadata"],
            controlled_metadata(),
        )

    def test_failed_metric_preserves_metadata(self):

        result, execute, failure = (
            self.execute_evaluation(
                synthetic_capture(),
                "context_precision",
                error=RuntimeError(
                    "Synthetic evaluation failure"
                ),
            )
        )

        self.assertIsNotNone(failure)

        execute.assert_awaited_once()

        self.assertEqual(
            result["status"],
            "failed",
        )

        self.assertIsNone(result["score"])

        self.assertEqual(
            result["error_type"],
            "RuntimeError",
        )

        self.assertEqual(
            result["retrieval_metadata"],
            controlled_metadata(),
        )

    def test_retrieval_and_judge_embeddings_are_distinct(self):

        record = synthetic_capture()

        metadata = controlled_metadata()

        metadata["embedding_model"] = (
            "synthetic-retrieval-model"
        )

        from ai_frameworks.evaluation.scope_metadata import (
            canonical_sha256,
        )

        metadata["dataset_sha256"] = (
            canonical_sha256({
                "dataset_documents":
                    metadata["dataset_documents"],

                "embedding_provider":
                    metadata["embedding_provider"],

                "embedding_model":
                    metadata["embedding_model"],
            })
        )

        record.update(metadata)

        result, _, failure = (
            self.execute_evaluation(
                record,
                "answer_relevancy",
            )
        )

        self.assertIsNone(failure)

        self.assertEqual(
            result["embedding_model"],
            "nomic-embed-text",
        )

        self.assertEqual(
            result["retrieval_metadata"][
                "embedding_model"
            ],
            "synthetic-retrieval-model",
        )

        self.assertEqual(
            result["strictness"],
            3,
        )

    def test_metric_output_excludes_raw_context(self):

        record = synthetic_capture()

        result, _, failure = (
            self.execute_evaluation(
                record,
                "faithfulness",
            )
        )

        self.assertIsNone(failure)

        for field in (
            "question",
            "reference",
            "response",
            "retrieved_contexts",
            "sources",
        ):

            self.assertNotIn(field, result)

        self.assertNotIn(
            record["retrieved_contexts"][0],
            json.dumps(result),
        )
