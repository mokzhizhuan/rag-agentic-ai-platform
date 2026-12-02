
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase

from ai_frameworks.evaluation.result_aggregator import (
    PROFILES,
    aggregate_records,
    read_records,
)


class EvaluationAggregatorTests(TestCase):

    def setUp(self):

        self.identity = {
            "case_id": "R10-test",
            "engine": "llamaindex",
            "prompt_profile": "grounded-v2",
            "generation_model": "llama3.2",
            "top_k": 1,
            "threshold": 0.15,
            "captured_at": "2026-12-02T00:00:00+00:00",
            "context_sha256": ["a" * 64],
        }

        self.quality = {
            **self.identity,
            "provider": "ollama",
            "quality_profile": "application-quality-v1",
            "source_count": 1,
            "citation_required": True,
            "citation_metrics": {},
            "abstention_metrics": {
                "answerable": True,
            },
            "performance_metrics": {},
        }

        self.metrics = [
            {
                **self.identity,
                "metric": name,
                "metric_profile": profile,
                "judge_model": "qwen2.5:3b",
                "embedding_model": "nomic-embed-text",
                "strictness": 3,
                "score": 0.8,
                "status": "success",
            }
            for name, profile in PROFILES.items()
        ]

    def test_quality_without_status(self):

        bundle = aggregate_records(
            [self.quality],
            self.metrics,
        )

        self.assertEqual(bundle["response_count"], 1)
        self.assertEqual(bundle["metric_count"], 5)

        self.assertEqual(
            bundle["responses"][0]["engine"],
            "llamaindex",
        )

    def test_explicit_success_status(self):

        legacy = aggregate_records(
            [self.quality],
            self.metrics,
        )

        explicit = aggregate_records(
            [{**self.quality, "status": "success"}],
            self.metrics,
        )

        self.assertEqual(legacy, explicit)

    def test_invalid_quality_status_rejected(self):

        for status in (
            "failed",
            "undefined",
            "not_applicable",
            None,
        ):

            with self.subTest(status=status):

                with self.assertRaises(ValueError):

                    aggregate_records(
                        [{**self.quality, "status": status}],
                        self.metrics,
                    )

    def test_invalid_quality_profile_rejected(self):

        with self.assertRaises(ValueError):

            aggregate_records(
                [{
                    **self.quality,
                    "quality_profile": "unsupported",
                }],
                self.metrics,
            )

    def test_duplicate_quality_rejected(self):

        with self.assertRaises(ValueError):

            aggregate_records(
                [self.quality, self.quality],
                self.metrics,
            )

    def test_incomplete_metrics_rejected(self):

        with self.assertRaises(ValueError):

            aggregate_records(
                [self.quality],
                self.metrics[:-1],
            )

    def test_duplicate_metric_rejected(self):

        with self.assertRaises(ValueError):

            aggregate_records(
                [self.quality],
                self.metrics + [self.metrics[0]],
            )

    def test_mismatched_context_rejected(self):

        metrics = [
            {
                **row,
                "context_sha256": ["b" * 64],
            }
            for row in self.metrics
        ]

        with self.assertRaises(ValueError):

            aggregate_records(
                [self.quality],
                metrics,
            )

    def test_failed_quality_log_rejected(self):

        with TemporaryDirectory() as directory:

            path = Path(directory) / "quality.txt"

            path.write_text(
                "QUALITY_FAILED: synthetic failure\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                ValueError,
                "Quality log contains failed records",
            ):

                read_records(path, "QUALITY_JSON")
