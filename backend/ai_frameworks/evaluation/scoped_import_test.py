
import json

from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from rest_framework.test import APIClient
from core.authentication import TokenUser

from ai_frameworks.evaluation.models import (
    EvaluationRun,
    EvaluationResponse,
    EvaluationMetricResult,
)

from ai_frameworks.evaluation.tests import (
    build_test_bundle,
)

from ai_frameworks.evaluation.scope_metadata_test import (
    controlled_metadata,
)

from ai_frameworks.evaluation.scope_metadata import (
    canonical_sha256,
    legacy_metadata,
)

from ai_frameworks.evaluation.management.commands.import_evaluation import (
    database_capture_fingerprint,
)


class ScopedEvaluationImportTests(TestCase):

    def setUp(self):

        self.owner = "scoped-evaluation-owner-a"

        self.bundle = build_test_bundle()

        row = self.bundle["responses"][0]

        row["retrieval_metadata"] = (
            controlled_metadata()
        )

        row["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v2"

    def import_bundle(
        self,
        bundle=None,
        owner=None,
        dry_run=False,
    ):

        if bundle is None:
            bundle = self.bundle

        if owner is None:
            owner = self.owner

        with TemporaryDirectory() as directory:

            path = Path(directory) / "scoped.json"

            path.write_text(
                json.dumps(
                    bundle,
                    allow_nan=False,
                ),
                encoding="utf-8",
            )

            call_command(
                "import_evaluation",
                str(path),
                owner_sub=owner,
                name="Scoped evaluation",
                confirm_owner=True,
                dry_run=dry_run,
                stdout=StringIO(),
            )

    def assert_empty_database(self):

        self.assertEqual(
            EvaluationRun.objects.count(),
            0,
        )

        self.assertEqual(
            EvaluationResponse.objects.count(),
            0,
        )

        self.assertEqual(
            EvaluationMetricResult.objects.count(),
            0,
        )

    def test_scoped_import_persists_metadata(self):

        self.import_bundle()

        response = EvaluationResponse.objects.get()

        self.assertEqual(
            response.retrieval_metadata,
            self.bundle["responses"][0][
                "retrieval_metadata"
            ],
        )

        self.assertEqual(
            response.abstention_metrics[
                "abstention_profile"
            ],
            "abstention-heuristic-v2",
        )

        self.assertEqual(
            EvaluationMetricResult.objects.count(),
            5,
        )

    def test_invalid_fingerprint_rejected(self):

        self.bundle["responses"][0][
            "retrieval_metadata"
        ]["dataset_sha256"] = "f" * 64

        with self.assertRaises(CommandError):

            self.import_bundle()

        self.assert_empty_database()

    def test_null_metadata_rejected(self):

        self.bundle["responses"][0][
            "retrieval_metadata"
        ] = None

        with self.assertRaises(CommandError):

            self.import_bundle()

        self.assert_empty_database()

    def test_partial_metadata_rejected(self):

        self.bundle["responses"][0][
            "retrieval_metadata"
        ].pop("embedding_model")

        with self.assertRaises(CommandError):

            self.import_bundle()

        self.assert_empty_database()

    def test_invalid_abstention_profile_rejected(self):

        self.bundle["responses"][0][
            "abstention_metrics"
        ]["abstention_profile"] = "unknown-version"

        with self.assertRaises(CommandError):

            self.import_bundle()

        self.assert_empty_database()

    def test_scoped_abstention_v1_rejected(self):

        self.bundle["responses"][0][
            "abstention_metrics"
        ]["abstention_profile"] = (
            "abstention-heuristic-v1"
        )

        with self.assertRaises(CommandError):

            self.import_bundle()

        self.assert_empty_database()

    def test_scoped_missing_abstention_rejected(self):

        self.bundle["responses"][0][
            "abstention_metrics"
        ].pop("abstention_profile")

        with self.assertRaises(CommandError):

            self.import_bundle()

        self.assert_empty_database()

    def test_legacy_import_preserved(self):

        bundle = build_test_bundle()

        bundle["responses"][0].pop(
            "retrieval_metadata",
            None,
        )

        self.import_bundle(bundle)

        response = EvaluationResponse.objects.get()

        self.assertEqual(
            response.retrieval_metadata,
            legacy_metadata(),
        )

    def test_dry_run_does_not_write(self):

        self.import_bundle(dry_run=True)

        self.assert_empty_database()

    def test_database_capture_key_matches(self):

        expected = database_capture_fingerprint(
            self.bundle["responses"][0]
        )

        self.import_bundle()

        response = EvaluationResponse.objects.get()

        self.assertEqual(
            response.capture_key,
            expected,
        )

        self.assertEqual(
            len(response.capture_key),
            64,
        )

    def test_distinct_corpora_have_distinct_keys(self):

        first = self.bundle["responses"][0]

        second = deepcopy(first)

        metadata = second["retrieval_metadata"]

        metadata["dataset_documents"][0][
            "content_sha256"
        ] = "d" * 64

        metadata["dataset_sha256"] = canonical_sha256({
            "dataset_documents":
                metadata["dataset_documents"],

            "embedding_provider":
                metadata["embedding_provider"],

            "embedding_model":
                metadata["embedding_model"],
        })

        self.bundle["responses"].append(second)

        self.bundle["response_count"] = 2

        self.bundle["metric_count"] = 10

        self.import_bundle()

        keys = list(
            EvaluationResponse.objects.values_list(
                "capture_key",
                flat=True,
            )
        )

        self.assertEqual(len(keys), 2)
        self.assertEqual(len(set(keys)), 2)

    def test_duplicate_scoped_capture_rejected(self):

        self.bundle["responses"].append(
            deepcopy(self.bundle["responses"][0])
        )

        self.bundle["response_count"] = 2
        self.bundle["metric_count"] = 10

        with self.assertRaises(CommandError):

            self.import_bundle()

        self.assert_empty_database()

    def test_owner_api_exposes_metadata(self):

        self.import_bundle()

        run = EvaluationRun.objects.get()

        client = APIClient()

        client.force_authenticate(
            user=TokenUser({
                "sub": self.owner,
            }),
        )

        response = client.get(
            f"/api/evaluation/{run.pk}/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        item = response.data["responses"][0]

        self.assertEqual(
            item["retrieval_metadata"],
            self.bundle["responses"][0][
                "retrieval_metadata"
            ],
        )

        self.assertNotIn(
            "retrieved_contexts",
            item,
        )

        self.assertNotIn(
            "response",
            item,
        )

    def test_other_owner_cannot_access_metadata(self):

        self.import_bundle()

        run = EvaluationRun.objects.get()

        client = APIClient()

        client.force_authenticate(
            user=TokenUser({
                "sub": "different-owner",
            }),
        )

        response = client.get(
            f"/api/evaluation/{run.pk}/"
        )

        self.assertEqual(
            response.status_code,
            404,
        )

    def test_historical_empty_metadata_serialized(self):

        self.import_bundle(build_test_bundle())

        EvaluationResponse.objects.update(
            retrieval_metadata={},
        )

        run = EvaluationRun.objects.get()

        client = APIClient()

        client.force_authenticate(
            user=TokenUser({
                "sub": self.owner,
            }),
        )

        response = client.get(
            f"/api/evaluation/{run.pk}/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertEqual(
            response.data["responses"][0][
                "retrieval_metadata"
            ],
            legacy_metadata(),
        )


    def test_scoped_import_preserves_abstention_v3(self):

        self.bundle["responses"][0][
            "abstention_metrics"
        ]["abstention_profile"] = (
            "abstention-heuristic-v3"
        )

        self.import_bundle()

        response = EvaluationResponse.objects.get()

        self.assertEqual(
            response.abstention_metrics[
                "abstention_profile"
            ],
            "abstention-heuristic-v3",
        )

        self.assertEqual(
            EvaluationMetricResult.objects.count(),
            5,
        )

    def test_v2_and_v3_bundles_remain_separate(self):

        v2 = deepcopy(self.bundle)
        v3 = deepcopy(self.bundle)

        v3["responses"][0]["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v3"

        self.import_bundle(v2)
        self.import_bundle(v3)

        self.assertEqual(
            EvaluationRun.objects.count(),
            2,
        )

        self.assertEqual(
            EvaluationResponse.objects.count(),
            2,
        )

        profiles = {
            item.abstention_metrics[
                "abstention_profile"
            ]
            for item in EvaluationResponse.objects.all()
        }

        self.assertEqual(
            profiles,
            {
                "abstention-heuristic-v2",
                "abstention-heuristic-v3",
            },
        )

        self.assertEqual(
            EvaluationMetricResult.objects.count(),
            10,
        )

    def test_v3_duplicate_import_is_idempotent(self):

        self.bundle["responses"][0][
            "abstention_metrics"
        ]["abstention_profile"] = (
            "abstention-heuristic-v3"
        )

        self.import_bundle()
        self.import_bundle()

        self.assertEqual(
            EvaluationRun.objects.count(),
            1,
        )

        self.assertEqual(
            EvaluationResponse.objects.count(),
            1,
        )

        self.assertEqual(
            EvaluationMetricResult.objects.count(),
            5,
        )
