
import json
import hashlib

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase

from ai_frameworks.evaluation.scope_metadata import (
    canonical_sha256,
    legacy_metadata,
    extract_scope_metadata,
    validate_scope_metadata,
    validate_capture_scope,
    scope_identity,
)

from ai_frameworks.evaluation.application_evaluator import (
    load_capture_records,
)

from ai_frameworks.evaluation.quality_evaluator import (
    evaluate_quality_record,
)


def controlled_metadata():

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

    return {
        **fingerprint_input,

        "retrieval_scope_profile":
            "document-scoped-v1",

        "scope_document_ids": [2, 5],

        "dataset_sha256":
            canonical_sha256(fingerprint_input),
    }


def synthetic_capture():

    context = (
        "Keycloak provides user authentication "
        "and single sign-on."
    )

    return {
        **controlled_metadata(),

        "case_id": "R02-keycloak",
        "engine": "custom",
        "provider": "ollama",
        "model": "llama3.2",
        "top_k": 2,
        "threshold": 0.15,

        "question":
            "What does Keycloak provide?",

        "reference": context,
        "answerable": True,

        "response": context + " [1]",

        "sources": [
            {
                "document_id": 2,
                "chunk_index": 0,
                "similarity": 0.9,
            }
        ],

        "metrics": {
            "retrieved_chunks": 1,
            "valid_citations": 1,
            "invalid_citations": 0,
            "total_ms": 1000,
        },

        "generation_performed": True,
        "status": "success",

        "captured_at":
            "2026-12-05T00:00:00+00:00",

        "prompt_profile": "original-v1",

        "retrieved_contexts": [context],

        "context_capture_profile":
            "benchmark-passage-v1",

        "context_characters": len(context),

        "context_sha256": [
            hashlib.sha256(
                context.encode("utf-8")
            ).hexdigest()
        ],
    }


class ScopeMetadataTests(SimpleTestCase):

    def test_valid_controlled_metadata(self):

        metadata = controlled_metadata()

        self.assertEqual(
            validate_scope_metadata(metadata),
            metadata,
        )

    def test_legacy_capture_preserved(self):

        self.assertEqual(
            extract_scope_metadata({}),
            legacy_metadata(),
        )

    def test_partial_metadata_rejected(self):

        with self.assertRaises(ValueError):

            extract_scope_metadata({
                "retrieval_scope_profile":
                    "document-scoped-v1",
            })

    def test_owner_wide_metadata(self):

        metadata = {
            "retrieval_scope_profile":
                "owner-wide-v1",

            "embedding_provider": "ollama",
            "embedding_model": "nomic-embed-text",

            "scope_document_ids": None,
            "dataset_documents": [],
            "dataset_sha256": None,
        }

        self.assertEqual(
            validate_scope_metadata(metadata),
            metadata,
        )

    def test_owner_wide_cannot_claim_scoped_ids(self):

        metadata = controlled_metadata()

        metadata["retrieval_scope_profile"] = (
            "owner-wide-v1"
        )

        with self.assertRaises(ValueError):

            validate_scope_metadata(metadata)

    def test_invalid_profile_rejected(self):

        metadata = controlled_metadata()

        metadata["retrieval_scope_profile"] = (
            "unknown"
        )

        with self.assertRaises(ValueError):

            validate_scope_metadata(metadata)

    def test_invalid_fingerprint_rejected(self):

        metadata = controlled_metadata()

        metadata["dataset_sha256"] = "c" * 64

        with self.assertRaises(ValueError):

            validate_scope_metadata(metadata)

    def test_modified_document_hash_rejected(self):

        metadata = controlled_metadata()

        metadata["dataset_documents"][0][
            "content_sha256"
        ] = "d" * 64

        with self.assertRaises(ValueError):

            validate_scope_metadata(metadata)

    def test_invalid_document_ids_rejected(self):

        for ids in (
            [],
            [2, 2],
            [True, 5],
            ["2", 5],
            [0, 5],
            [-1, 5],
            None,
        ):

            with self.subTest(ids=ids):

                metadata = controlled_metadata()

                metadata["scope_document_ids"] = ids

                with self.assertRaises(ValueError):

                    validate_scope_metadata(metadata)

    def test_unexpected_filename_rejected(self):

        metadata = controlled_metadata()

        metadata["dataset_documents"][0][
            "filename"
        ] = "unexpected.txt"

        with self.assertRaises(ValueError):

            validate_scope_metadata(metadata)

    def test_invalid_chunk_count_rejected(self):

        metadata = controlled_metadata()

        metadata["dataset_documents"][0][
            "chunk_count"
        ] = 0

        with self.assertRaises(ValueError):

            validate_scope_metadata(metadata)

    def test_nonlocal_provider_rejected(self):

        metadata = controlled_metadata()

        metadata["embedding_provider"] = "openai"

        with self.assertRaises(ValueError):

            validate_scope_metadata(metadata)

    def test_outside_scope_source_rejected(self):

        record = synthetic_capture()

        record["sources"][0]["document_id"] = 999

        with self.assertRaises(ValueError):

            validate_capture_scope(record)

    def test_valid_scoped_source(self):

        record = synthetic_capture()

        self.assertEqual(
            validate_capture_scope(record),
            controlled_metadata(),
        )

    def test_scope_identity_deterministic(self):

        self.assertEqual(
            scope_identity(controlled_metadata()),
            scope_identity(controlled_metadata()),
        )

    def test_scope_identity_distinguishes_profiles(self):

        self.assertNotEqual(
            scope_identity(controlled_metadata()),
            scope_identity(legacy_metadata()),
        )

    def test_metadata_copy_is_independent(self):

        metadata = controlled_metadata()

        validated = validate_scope_metadata(metadata)

        validated["scope_document_ids"].append(100)

        self.assertEqual(
            metadata["scope_document_ids"],
            [2, 5],
        )


class ScopeMetadataIntegrationTests(SimpleTestCase):

    def load_records(self, records, failed=False):

        with TemporaryDirectory() as directory:

            path = Path(directory) / "capture.txt"

            lines = [
                "CAPTURE_JSON: " + json.dumps(record)
                for record in records
            ]

            if failed:

                lines.append(
                    "CAPTURE_FAILED: "
                    "R02-keycloak langflow RuntimeError"
                )

            path.write_text(
                "\n".join(lines),
                encoding="utf-8",
            )

            return load_capture_records(path)

    def test_loader_preserves_original_capture(self):

        record = synthetic_capture()

        self.assertEqual(
            self.load_records([record]),
            [record],
        )

    def test_loader_rejects_failed_capture_run(self):

        with self.assertRaisesRegex(
            ValueError,
            "failed records",
        ):

            self.load_records(
                [synthetic_capture()],
                failed=True,
            )

    def test_loader_rejects_invalid_dataset_hash(self):

        record = synthetic_capture()

        record["dataset_sha256"] = "e" * 64

        with self.assertRaises(ValueError):

            self.load_records([record])

    def test_loader_rejects_outside_scope_source(self):

        record = synthetic_capture()

        record["sources"][0]["document_id"] = 999

        with self.assertRaises(ValueError):

            self.load_records([record])

    def test_loader_rejects_duplicate_capture(self):

        record = synthetic_capture()

        with self.assertRaisesRegex(
            ValueError,
            "Duplicate evaluation record",
        ):

            self.load_records([
                record,
                deepcopy(record),
            ])

    def test_loader_distinguishes_scope_profiles(self):

        controlled = synthetic_capture()

        historical = deepcopy(controlled)

        for field in controlled_metadata():

            historical.pop(field)

        records = self.load_records([
            controlled,
            historical,
        ])

        self.assertEqual(len(records), 2)

    def test_quality_preserves_scope_metadata(self):

        quality = evaluate_quality_record(
            synthetic_capture()
        )

        self.assertEqual(
            quality["retrieval_metadata"],
            controlled_metadata(),
        )

    def test_quality_preserves_abstention_version(self):

        quality = evaluate_quality_record(
            synthetic_capture()
        )

        self.assertEqual(
            quality["abstention_metrics"][
                "abstention_profile"
            ],
            "abstention-heuristic-v2",
        )

    def test_quality_rejects_outside_scope_source(self):

        record = synthetic_capture()

        record["sources"][0]["document_id"] = 999

        with self.assertRaises(ValueError):

            evaluate_quality_record(record)

    def test_quality_legacy_compatibility(self):

        record = synthetic_capture()

        for field in controlled_metadata():

            record.pop(field)

        quality = evaluate_quality_record(record)

        self.assertEqual(
            quality["retrieval_metadata"],
            legacy_metadata(),
        )
