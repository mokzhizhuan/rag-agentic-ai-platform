
import os

from unittest.mock import patch

from django.test import TestCase, SimpleTestCase

from knowledge.models import (
    KnowledgeDocument,
    KnowledgeChunk,
)

from knowledge.document_scope import DocumentScopeError

from ai_frameworks.evaluation.dataset_scope import (
    OWNER_WIDE_PROFILE,
    DOCUMENT_SCOPED_PROFILE,
    EVALUATION_FILENAMES,
    EvaluationScopeError,
    canonical_sha256,
    get_scope_profile,
    resolve_evaluation_scope,
)


MODULE = "ai_frameworks.evaluation.dataset_scope"


class EvaluationScopeProfileTests(SimpleTestCase):

    def test_default_owner_wide_profile(self):

        with patch.dict(os.environ, {}, clear=False):

            os.environ.pop("RAG_CAPTURE_SCOPE", None)

            self.assertEqual(
                get_scope_profile(),
                OWNER_WIDE_PROFILE,
            )

    def test_explicit_document_scoped_profile(self):

        with patch.dict(
            os.environ,
            {"RAG_CAPTURE_SCOPE": DOCUMENT_SCOPED_PROFILE},
        ):

            self.assertEqual(
                get_scope_profile(),
                DOCUMENT_SCOPED_PROFILE,
            )

    def test_invalid_profile_rejected(self):

        with patch.dict(
            os.environ,
            {"RAG_CAPTURE_SCOPE": "invalid-profile"},
        ):

            with self.assertRaises(EvaluationScopeError):

                get_scope_profile()

    def test_empty_profile_rejected(self):

        with patch.dict(
            os.environ,
            {"RAG_CAPTURE_SCOPE": ""},
        ):

            with self.assertRaises(EvaluationScopeError):

                get_scope_profile()

    def test_canonical_hash_deterministic(self):

        first = {"a": 1, "b": 2}
        second = {"b": 2, "a": 1}

        self.assertEqual(
            canonical_sha256(first),
            canonical_sha256(second),
        )

    def test_canonical_hash_changes_with_content(self):

        self.assertNotEqual(
            canonical_sha256({"text": "Original"}),
            canonical_sha256({"text": "Modified"}),
        )

    def test_invalid_owner_rejected(self):

        for owner in (None, "", " ", 123):

            with self.subTest(owner=owner):

                with self.assertRaises(EvaluationScopeError):

                    resolve_evaluation_scope(owner)


class EvaluationDatasetScopeTests(TestCase):

    def setUp(self):

        env_patch = patch.dict(
            os.environ,
            {
                "RAG_CAPTURE_SCOPE":
                    DOCUMENT_SCOPED_PROFILE,
            },
        )

        env_patch.start()
        self.addCleanup(env_patch.stop)

        config_patch = patch(
            f"{MODULE}.config",
            return_value=(
                "ollama",
                "nomic-embed-text",
            ),
        )

        self.mock_config = config_patch.start()
        self.addCleanup(config_patch.stop)

        self.first = self.create_document(
            "owner-a",
            EVALUATION_FILENAMES[0],
            "Keycloak provides authentication.",
        )

        self.second = self.create_document(
            "owner-a",
            EVALUATION_FILENAMES[1],
            "TextNode stores text and associated metadata.",
        )

        self.unrelated = self.create_document(
            "owner-a",
            "unrelated.txt",
            "Unrelated evaluation content.",
        )

        self.foreign = self.create_document(
            "owner-b",
            EVALUATION_FILENAMES[0],
            "Private Owner B document.",
        )

    def create_document(
        self,
        owner,
        filename,
        text,
        status="ready",
        provider="ollama",
        model="nomic-embed-text",
    ):

        document = KnowledgeDocument.objects.create(
            owner_sub=owner,
            filename=filename,
            byte_size=len(text.encode("utf-8")),
            status=status,
            chunk_count=1,
            embedding_provider=provider,
            embedding_model=model,
        )

        KnowledgeChunk.objects.create(
            document=document,
            index=0,
            text=text,
            embedding=[1.0, 0.0, 0.0],
        )

        return document

    def resolve(self):

        return resolve_evaluation_scope("owner-a")

    def test_owner_wide_mode_preserved(self):

        with patch.dict(
            os.environ,
            {"RAG_CAPTURE_SCOPE": OWNER_WIDE_PROFILE},
        ):

            scope, metadata = self.resolve()

        self.assertIsNone(scope)
        self.assertIsNone(metadata["dataset_sha256"])
        self.assertEqual(metadata["dataset_documents"], [])

    def test_controlled_documents_selected(self):

        scope, metadata = self.resolve()

        self.assertEqual(
            scope,
            [self.first.pk, self.second.pk],
        )

        self.assertEqual(
            metadata["scope_document_ids"],
            scope,
        )

        self.assertEqual(
            metadata["retrieval_scope_profile"],
            DOCUMENT_SCOPED_PROFILE,
        )

    def test_unrelated_and_foreign_documents_excluded(self):

        scope, _ = self.resolve()

        self.assertNotIn(self.unrelated.pk, scope)
        self.assertNotIn(self.foreign.pk, scope)

    def test_missing_document_rejected(self):

        self.second.delete()

        with self.assertRaises(EvaluationScopeError):

            self.resolve()

    def test_duplicate_filename_rejected(self):

        self.create_document(
            "owner-a",
            EVALUATION_FILENAMES[0].upper(),
            "Duplicate evaluation document.",
        )

        with self.assertRaises(EvaluationScopeError):

            self.resolve()

    def test_unready_document_rejected(self):

        self.second.status = "processing"
        self.second.save(update_fields=["status"])

        with self.assertRaises(EvaluationScopeError):

            self.resolve()

    def test_incompatible_embedding_model_rejected(self):

        self.second.embedding_model = "different-model"

        self.second.save(
            update_fields=["embedding_model"]
        )

        with self.assertRaises(DocumentScopeError):

            self.resolve()

    def test_nonlocal_provider_rejected(self):

        self.mock_config.return_value = (
            "openai",
            "text-embedding-3-small",
        )

        with self.assertRaises(EvaluationScopeError):

            self.resolve()

    def test_empty_indexed_document_rejected(self):

        KnowledgeChunk.objects.filter(
            document=self.second
        ).delete()

        with self.assertRaises(EvaluationScopeError):

            self.resolve()

    def test_chunk_count_mismatch_rejected(self):

        self.second.chunk_count = 2
        self.second.save(update_fields=["chunk_count"])

        with self.assertRaises(EvaluationScopeError):

            self.resolve()

    def test_deterministic_dataset_fingerprint(self):

        first_scope, first_metadata = self.resolve()
        second_scope, second_metadata = self.resolve()

        self.assertEqual(first_scope, second_scope)
        self.assertEqual(first_metadata, second_metadata)

        self.assertEqual(
            len(first_metadata["dataset_sha256"]),
            64,
        )

    def test_fingerprint_changes_with_indexed_text(self):

        _, before = self.resolve()

        KnowledgeChunk.objects.filter(
            document=self.second,
        ).update(text="Modified indexed content.")

        _, after = self.resolve()

        self.assertNotEqual(
            before["dataset_sha256"],
            after["dataset_sha256"],
        )

    def test_fingerprint_independent_of_database_ids(self):

        _, original = self.resolve()

        self.create_document(
            "owner-c",
            EVALUATION_FILENAMES[0],
            "Keycloak provides authentication.",
        )

        self.create_document(
            "owner-c",
            EVALUATION_FILENAMES[1],
            "TextNode stores text and associated metadata.",
        )

        _, copied = resolve_evaluation_scope("owner-c")

        self.assertNotEqual(
            original["scope_document_ids"],
            copied["scope_document_ids"],
        )

        self.assertEqual(
            original["dataset_sha256"],
            copied["dataset_sha256"],
        )

    def test_unrelated_content_does_not_change_fingerprint(self):

        _, before = self.resolve()

        KnowledgeChunk.objects.filter(
            document=self.unrelated,
        ).update(text="Changed unrelated content.")

        _, after = self.resolve()

        self.assertEqual(
            before["dataset_sha256"],
            after["dataset_sha256"],
        )

    def test_missing_owner_dataset_rejected(self):

        with self.assertRaises(EvaluationScopeError):

            resolve_evaluation_scope("unknown-owner")

    def test_scope_metadata_contains_no_raw_text(self):

        _, metadata = self.resolve()

        for document in metadata["dataset_documents"]:

            self.assertEqual(
                set(document),
                {
                    "filename",
                    "chunk_count",
                    "content_sha256",
                },
            )
