
from copy import deepcopy

from django.test import SimpleTestCase

from ai_frameworks.evaluation.result_aggregator import (
    PROFILES,
    aggregate_records,
    capture_key,
)

from ai_frameworks.evaluation.scope_metadata import (
    canonical_sha256,
    legacy_metadata,
)

from ai_frameworks.evaluation.scope_metadata_test import (
    controlled_metadata,
)


class ScopedAggregatorTests(SimpleTestCase):

    def setUp(self):

        self.metadata = controlled_metadata()

        self.identity = {
            "case_id": "R02-keycloak",
            "engine": "langflow",
            "prompt_profile": "langflow-workflow-v1",
            "generation_model": "llama3.2:latest",
            "top_k": 2,
            "threshold": 0.15,
            "captured_at": "2026-12-05T00:00:00+00:00",
            "context_sha256": ["a" * 64],
        }

        self.quality = {
            **self.identity,

            "retrieval_metadata":
                deepcopy(self.metadata),

            "provider": "ollama",

            "quality_profile":
                "application-quality-v1",

            "source_count": 1,
            "citation_required": True,
            "citation_metrics": {},

            "abstention_metrics": {
                "answerable": True,
                "abstention_profile":
                    "abstention-heuristic-v2",
            },

            "performance_metrics": {
                "retrieved_chunks": 1,
                "supplied_chunks": 1,
            },

            "status": "success",
        }

        self.metrics = [
            {
                **self.identity,

                "retrieval_metadata":
                    deepcopy(self.metadata),

                "metric": name,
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
            }

            for name, profile in PROFILES.items()
        ]

    def aggregate(self):

        return aggregate_records(
            [self.quality],
            self.metrics,
        )

    def change_dataset(self, metadata):

        metadata["dataset_documents"][0][
            "content_sha256"
        ] = "f" * 64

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

    def test_scoped_bundle_preserves_metadata(self):

        bundle = self.aggregate()

        response = bundle["responses"][0]

        self.assertEqual(
            response["retrieval_metadata"],
            self.metadata,
        )

        self.assertEqual(
            bundle["response_count"],
            1,
        )

        self.assertEqual(
            bundle["metric_count"],
            5,
        )

    def test_scoped_bundle_preserves_abstention_v2(self):

        response = self.aggregate()["responses"][0]

        self.assertEqual(
            response["abstention_metrics"][
                "abstention_profile"
            ],
            "abstention-heuristic-v2",
        )

    def test_mismatched_dataset_rejected(self):

        self.change_dataset(
            self.metrics[0]["retrieval_metadata"]
        )

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_mismatched_document_ids_rejected(self):

        self.metrics[0]["retrieval_metadata"][
            "scope_document_ids"
        ] = [100, 200]

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_missing_metric_metadata_rejected(self):

        self.metrics[0].pop(
            "retrieval_metadata"
        )

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_missing_quality_metadata_rejected(self):

        self.quality.pop(
            "retrieval_metadata"
        )

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_invalid_quality_fingerprint_rejected(self):

        self.quality["retrieval_metadata"][
            "dataset_sha256"
        ] = "b" * 64

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_invalid_metric_fingerprint_rejected(self):

        self.metrics[0]["retrieval_metadata"][
            "dataset_sha256"
        ] = "c" * 64

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_null_metadata_rejected(self):

        self.metrics[0]["retrieval_metadata"] = None

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_legacy_bundle_compatible(self):

        self.quality.pop("retrieval_metadata")

        self.quality["abstention_metrics"].pop(
            "abstention_profile"
        )

        for row in self.metrics:

            row.pop("retrieval_metadata")

        response = self.aggregate()["responses"][0]

        self.assertEqual(
            response["retrieval_metadata"],
            legacy_metadata(),
        )

    def test_controlled_abstention_v1_rejected(self):

        self.quality["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v1"

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_controlled_missing_abstention_profile_rejected(
        self,
    ):

        self.quality["abstention_metrics"].pop(
            "abstention_profile"
        )

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_unknown_abstention_profile_rejected(self):

        self.quality["abstention_metrics"][
            "abstention_profile"
        ] = "unknown-version"

        with self.assertRaises(ValueError):

            self.aggregate()

    def test_scope_changes_capture_identity(self):

        first = deepcopy(self.quality)
        second = deepcopy(self.quality)

        self.change_dataset(
            second["retrieval_metadata"]
        )

        self.assertNotEqual(
            capture_key(first),
            capture_key(second),
        )

    def test_explicit_legacy_matches_implicit_legacy(self):

        first = deepcopy(self.quality)
        second = deepcopy(self.quality)

        first.pop("retrieval_metadata")

        second["retrieval_metadata"] = (
            legacy_metadata()
        )

        self.assertEqual(
            capture_key(first),
            capture_key(second),
        )

    def test_metric_embedding_configuration_preserved(self):

        response = self.aggregate()["responses"][0]

        self.assertEqual(
            response["retrieval_metadata"][
                "embedding_model"
            ],
            "nomic-embed-text",
        )

        self.assertIsNone(
            response["metrics"]["faithfulness"][
                "embedding_model"
            ]
        )

        self.assertEqual(
            response["metrics"]["answer_relevancy"][
                "embedding_model"
            ],
            "nomic-embed-text",
        )

    def test_raw_context_not_copied_to_bundle(self):

        self.quality["retrieved_contexts"] = [
            "Internal evidence."
        ]

        self.quality["response"] = (
            "Internal generated answer."
        )

        response = self.aggregate()["responses"][0]

        self.assertNotIn(
            "retrieved_contexts",
            response,
        )

        self.assertNotIn(
            "response",
            response,
        )

    def test_scoped_bundle_preserves_abstention_v3(self):

        self.quality["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v3"

        bundle = self.aggregate()

        response = bundle["responses"][0]

        self.assertEqual(
            response["abstention_metrics"][
                "abstention_profile"
            ],
            "abstention-heuristic-v3",
        )

        self.assertEqual(
            bundle["metric_count"],
            5,
        )

    def test_abstention_version_does_not_change_capture_identity(
        self,
    ):

        v2 = deepcopy(self.quality)
        v3 = deepcopy(self.quality)

        v3["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v3"

        self.assertEqual(
            capture_key(v2),
            capture_key(v3),
        )

    def test_v2_and_v3_duplicate_quality_capture_rejected(
        self,
    ):

        v2 = deepcopy(self.quality)
        v3 = deepcopy(self.quality)

        v3["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v3"

        with self.assertRaisesRegex(
            ValueError,
            "Duplicate quality record",
        ):

            aggregate_records(
                [v2, v3],
                self.metrics,
            )
