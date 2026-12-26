
import copy
import json
import tempfile

from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.test import TestCase

from .models import (
    EvaluationRun,
    EvaluationResponse,
    EvaluationMetricResult,
)

from .result_aggregator import PROFILES
from core.test_people import ENGINEER, people, signed_in


def build_test_bundle():

    metrics = {}

    for name, profile in PROFILES.items():

        metrics[name] = {

            "metric_profile": profile,

            "judge_model": "qwen2.5:3b",

            "embedding_model": (
                "nomic-embed-text"
                if name == "answer_relevancy"
                else None
            ),

            "strictness": (
                3
                if name == "answer_relevancy"
                else None
            ),

            "score": 0.8,

            "status": "success",

            "duration_seconds": 1.0,

            "retry_policy": "disabled",

            "attempts": 1,

            "validation_failures": 0,

            "recovered": False,

            "score_origin": "ragas",

            "error_type": None,
        }

    response = {

        "case_id": "TEST-01",

        "engine": "custom",

        "prompt_profile": "grounded-v2",

        "generation_model": "llama3.2",

        "provider": "ollama",

        "top_k": 1,

        "threshold": 0.15,

        "captured_at":
            "2026-12-01T12:00:00+00:00",

        "context_sha256": ["a" * 64],

        "quality_profile":
            "application-quality-v1",

        "source_count": 1,

        "citation_required": True,

        "citation_metrics": {
            "citation_present": True,
            "citation_count": 1,
            "citation_validity_rate": 1.0,
        },

        "abstention_metrics": {
            "answerable": True,
            "false_refusal": False,
            "abstention_outcome":
                "answer_attempt",
        },

        "performance_metrics": {
            "total_ms": 1000.0,
            "retrieved_chunks": 1,
        },

        "metrics": metrics,
    }

    return {

        "schema_version":
            "evaluation-bundle-v1",

        "metric_profiles":
            PROFILES.copy(),

        "response_count": 1,

        "metric_count": len(PROFILES),

        "responses": [response],
    }


class EvaluationImportTests(TestCase):

    def setUp(self):

        self.temp_dir = (
            tempfile.TemporaryDirectory()
        )

        self.addCleanup(
            self.temp_dir.cleanup
        )

        self.bundle = build_test_bundle()

        self.bundle_path = (
            Path(self.temp_dir.name)
            / "evaluation-test.json"
        )

        self.owner = "test-evaluation-owner"

    def write_bundle(self, bundle):

        self.bundle_path.write_text(
            json.dumps(
                bundle,
                allow_nan=False,
            ),
            encoding="utf-8",
        )

    def run_import(self, bundle=None, **kwargs):

        if bundle is None:
            bundle = self.bundle

        self.write_bundle(bundle)

        options = {

            "owner_sub": self.owner,

            "name": "Evaluation import test",

            "confirm_owner": True,

            "stdout": StringIO(),
        }

        options.update(kwargs)

        call_command(
            "import_evaluation",
            str(self.bundle_path),
            **options,
        )

        return options["stdout"].getvalue()

    def assert_counts(
        self,
        runs,
        responses,
        metrics,
    ):

        self.assertEqual(
            EvaluationRun.objects.count(),
            runs,
        )

        self.assertEqual(
            EvaluationResponse.objects.count(),
            responses,
        )

        self.assertEqual(
            EvaluationMetricResult.objects.count(),
            metrics,
        )

    # T01: Dry run must not write records.

    def test_dry_run(self):

        output = self.run_import(
            dry_run=True,
        )

        self.assertIn(
            "DRY RUN: PASS",
            output,
        )

        self.assert_counts(0, 0, 0)

    # T02: Valid import.

    def test_valid_import(self):

        output = self.run_import()

        self.assertIn(
            "EVALUATION IMPORT: PASS",
            output,
        )

        self.assert_counts(1, 1, 5)

        run = EvaluationRun.objects.get()

        self.assertEqual(
            run.owner_sub,
            self.owner,
        )

    # T03: Duplicate import protection.

    def test_duplicate_import(self):

        self.run_import()

        output = self.run_import()

        self.assertIn(
            "Already imported",
            output,
        )

        self.assert_counts(1, 1, 5)

    # T04: Invalid metric score.

    def test_invalid_score(self):

        bundle = copy.deepcopy(
            self.bundle
        )

        bundle["responses"][0][
            "metrics"
        ]["faithfulness"]["score"] = 1.5

        with self.assertRaises(CommandError):

            self.run_import(bundle)

        self.assert_counts(0, 0, 0)

    # T05: Missing metric.

    def test_missing_metric(self):

        bundle = copy.deepcopy(
            self.bundle
        )

        del bundle["responses"][0][
            "metrics"
        ]["faithfulness"]

        bundle["metric_count"] = 4

        with self.assertRaises(CommandError):

            self.run_import(bundle)

        self.assert_counts(0, 0, 0)

    # T06: Missing owner confirmation.

    def test_missing_owner_confirmation(self):

        with self.assertRaises(CommandError):

            self.run_import(
                confirm_owner=False,
            )

        self.assert_counts(0, 0, 0)

    # T07: Preserve nullable metric scores.

    def test_nullable_score(self):

        bundle = copy.deepcopy(
            self.bundle
        )

        metric = bundle["responses"][0][
            "metrics"
        ]["faithfulness"]

        metric["status"] = "undefined"

        metric["score"] = None

        self.run_import(bundle)

        result = (
            EvaluationMetricResult.objects.get(
                metric_name="faithfulness"
            )
        )

        self.assertIsNone(
            result.score
        )

        self.assertEqual(
            result.status,
            "undefined",
        )

        self.assert_counts(1, 1, 5)

    # T08: Failed metric cannot have a score.

    def test_invalid_failed_score(self):

        bundle = copy.deepcopy(
            self.bundle
        )

        metric = bundle["responses"][0][
            "metrics"
        ]["faithfulness"]

        metric["status"] = "failed"

        metric["score"] = 0.5

        with self.assertRaises(CommandError):

            self.run_import(bundle)

        self.assert_counts(0, 0, 0)

    # T09: Reject duplicate capture records.

    def test_duplicate_capture(self):

        bundle = copy.deepcopy(
            self.bundle
        )

        bundle["responses"].append(
            copy.deepcopy(
                bundle["responses"][0]
            )
        )

        bundle["response_count"] = 2

        bundle["metric_count"] = 10

        with self.assertRaises(CommandError):

            self.run_import(bundle)

        self.assert_counts(0, 0, 0)

    # T10: Roll back a partially completed import.

    def test_transaction_rollback(self):

        original_create = (
            EvaluationMetricResult.objects.create
        )

        calls = 0

        def fail_after_first_metric(**kwargs):

            nonlocal calls

            calls += 1

            if calls == 2:

                raise IntegrityError(
                    "Simulated database failure."
                )

            return original_create(
                **kwargs
            )

        with patch.object(
            EvaluationMetricResult.objects,
            "create",
            side_effect=fail_after_first_metric,
        ):

            with self.assertRaises(
                IntegrityError
            ):

                self.run_import()

        self.assertEqual(calls, 2)

        self.assert_counts(0, 0, 0)

    # T11: Reject incorrect context fingerprints.

    def test_invalid_context_hash(self):

        bundle = copy.deepcopy(
            self.bundle
        )

        bundle["responses"][0][
            "context_sha256"
        ] = ["invalid-hash"]

        with self.assertRaises(CommandError):

            self.run_import(bundle)

        self.assert_counts(0, 0, 0)

    # T12: Reject incorrect metric profiles.

    def test_invalid_metric_profile(self):

        bundle = copy.deepcopy(
            self.bundle
        )

        bundle["responses"][0][
            "metrics"
        ]["faithfulness"][
            "metric_profile"
        ] = "unexpected-profile"

        with self.assertRaises(CommandError):

            self.run_import(bundle)

        self.assert_counts(0, 0, 0)


from rest_framework.test import APIClient

from core.authentication import TokenUser


@people()
class EvaluationAPITests(TestCase):

    def setUp(self):

        self.client = APIClient()

        self.owner_a = TokenUser({
            "sub": "evaluation-owner-a", "realm_access": {"roles": [ENGINEER]},
            "preferred_username": "owner-a",
        })

        self.owner_b = TokenUser({
            "sub": "evaluation-owner-b", "realm_access": {"roles": [ENGINEER]},
            "preferred_username": "owner-b",
        })

        self.run_a = self.create_run(
            self.owner_a.sub,
            "Owner A evaluation",
        )

        self.run_b = self.create_run(
            self.owner_b.sub,
            "Owner B evaluation",
        )

    def create_run(self, owner, name):

        with tempfile.TemporaryDirectory() as directory:

            path = (
                Path(directory)
                / "evaluation-api-test.json"
            )

            path.write_text(
                json.dumps(
                    build_test_bundle(),
                    allow_nan=False,
                ),
                encoding="utf-8",
            )

            call_command(
                "import_evaluation",
                str(path),
                owner_sub=owner,
                name=name,
                confirm_owner=True,
                stdout=StringIO(),
            )

        return EvaluationRun.objects.get(
            owner_sub=owner,
        )

    def test_unauthenticated_overview(self):

        response = self.client.get(
            "/api/evaluation/"
        )

        self.assertEqual(
            response.status_code,
            401,
        )

    def test_unauthenticated_detail(self):

        response = self.client.get(
            f"/api/evaluation/{self.run_a.pk}/"
        )

        self.assertEqual(
            response.status_code,
            401,
        )

    def test_owner_filtered_overview(self):

        self.client.force_authenticate(
            user=self.owner_a,
        )

        response = self.client.get(
            "/api/evaluation/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.data["total_runs"],
            1,
        )

        runs = response.data["runs"]

        self.assertEqual(len(runs), 1)

        self.assertEqual(
            runs[0]["id"],
            self.run_a.pk,
        )

        self.assertEqual(
            runs[0]["response_count"],
            1,
        )

        self.assertEqual(
            runs[0]["metric_count"],
            5,
        )

    def test_owner_detail(self):

        self.client.force_authenticate(
            user=self.owner_a,
        )

        response = self.client.get(
            f"/api/evaluation/{self.run_a.pk}/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.data["run"]["id"],
            self.run_a.pk,
        )

        responses = response.data["responses"]

        self.assertEqual(
            len(responses),
            1,
        )

        self.assertEqual(
            len(responses[0]["metrics"]),
            5,
        )

        self.assertEqual(
            responses[0]["metrics"][
                "faithfulness"
            ]["score"],
            0.8,
        )

    def test_cross_owner_detail_denied(self):

        self.client.force_authenticate(
            user=self.owner_a,
        )

        response = self.client.get(
            f"/api/evaluation/{self.run_b.pk}/"
        )

        self.assertEqual(
            response.status_code,
            404,
        )

    def test_missing_run(self):

        self.client.force_authenticate(
            user=self.owner_a,
        )

        missing_id = max(
            self.run_a.pk,
            self.run_b.pk,
        ) + 100

        response = self.client.get(
            f"/api/evaluation/{missing_id}/"
        )

        self.assertEqual(
            response.status_code,
            404,
        )

    def test_overview_read_only(self):

        self.client.force_authenticate(
            user=self.owner_a,
        )

        response = self.client.post(
            "/api/evaluation/",
            {},
            format="json",
        )

        self.assertIn(
            response.status_code,
            (403, 405),
        )

    def test_detail_read_only(self):

        self.client.force_authenticate(
            user=self.owner_a,
        )

        response = self.client.delete(
            f"/api/evaluation/{self.run_a.pk}/"
        )

        self.assertIn(
            response.status_code,
            (403, 405),
        )

        self.assertTrue(
            EvaluationRun.objects.filter(
                pk=self.run_a.pk,
            ).exists()
        )

    def test_null_score_preserved(self):

        EvaluationMetricResult.objects.filter(
            response__run=self.run_a,
            metric_name="faithfulness",
        ).update(
            score=None,
            status="undefined",
        )

        self.client.force_authenticate(
            user=self.owner_a,
        )

        response = self.client.get(
            f"/api/evaluation/{self.run_a.pk}/"
        )

        metric = response.data[
            "responses"
        ][0]["metrics"]["faithfulness"]

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertIsNone(
            metric["score"]
        )

        self.assertEqual(
            metric["status"],
            "undefined",
        )

    def test_empty_owner_overview(self):

        self.client.force_authenticate(
            user=signed_in("evaluation-empty-owner", ENGINEER),
        )

        response = self.client.get(
            "/api/evaluation/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.data["runs"],
            [],
        )

        self.assertEqual(
            response.data["total_runs"],
            0,
        )
