
from unittest.mock import patch

from django.test import TestCase

from knowledge.models import (
    KnowledgeDocument,
    KnowledgeChunk,
)

from knowledge.document_scope import (
    DocumentScopeError,
    validate_document_scope,
)

from knowledge.retrieval import (
    RetrievalError,
    retrieve_passages,
)


class DocumentScopeTests(TestCase):

    def setUp(self):

        self.config_patch = patch(
            "knowledge.retrieval.config",
            return_value=(
                "ollama",
                "nomic-embed-text",
            ),
        )

        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

        self.embed_patch = patch(
            "knowledge.retrieval.embed",
            return_value=[[1.0, 0.0, 0.0]],
        )

        self.mock_embed = self.embed_patch.start()
        self.addCleanup(self.embed_patch.stop)

        self.env_patch = patch.dict(
            "os.environ",
            {
                "RAG_TOP_K": "2",
                "RAG_MIN_SIMILARITY": "0.15",
            },
        )

        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        self.target = self.create_document(
            "owner-a",
            "Keycloak provides authentication.",
            vector=[0.8, 0.6, 0.0],
        )

        self.unrelated = self.create_document(
            "owner-a",
            "Unrelated authorized document.",
        )

        self.foreign = self.create_document(
            "owner-b",
            "Private Owner B document.",
        )

    def create_document(
        self,
        owner,
        text,
        vector=None,
        status="ready",
        provider="ollama",
        model="nomic-embed-text",
    ):

        document = KnowledgeDocument.objects.create(
            owner_sub=owner,
            filename="scope-test.txt",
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
            embedding=(
                vector
                if vector is not None
                else [1.0, 0.0, 0.0]
            ),
        )

        return document

    def retrieve(self, document_ids=None):

        return retrieve_passages(
            "What does Keycloak provide?",
            "owner-a",
            document_ids=document_ids,
        )

    def test_default_owner_wide_retrieval(self):

        passages = self.retrieve()

        self.assertEqual(
            {p["document_id"] for p in passages},
            {self.target.pk, self.unrelated.pk},
        )

    def test_single_document_scope(self):

        passages = self.retrieve(
            [self.target.pk]
        )

        self.assertEqual(len(passages), 1)

        self.assertEqual(
            passages[0]["document_id"],
            self.target.pk,
        )

    def test_multiple_document_scope(self):

        passages = self.retrieve([
            self.target.pk,
            self.unrelated.pk,
        ])

        self.assertEqual(
            {p["document_id"] for p in passages},
            {self.target.pk, self.unrelated.pk},
        )

    def test_cross_owner_scope_rejected(self):

        with self.assertRaises(RetrievalError):

            self.retrieve([self.foreign.pk])

        self.mock_embed.assert_not_called()

    def test_mixed_owner_scope_rejected(self):

        with self.assertRaises(RetrievalError):

            self.retrieve([
                self.target.pk,
                self.foreign.pk,
            ])

        self.mock_embed.assert_not_called()

    def test_empty_scope_rejected(self):

        with self.assertRaises(RetrievalError):

            self.retrieve([])

        self.mock_embed.assert_not_called()

    def test_nonexistent_document_rejected(self):

        with self.assertRaises(RetrievalError):

            self.retrieve([999999999])

        self.mock_embed.assert_not_called()

    def test_duplicate_document_rejected(self):

        with self.assertRaises(RetrievalError):

            self.retrieve([
                self.target.pk,
                self.target.pk,
            ])

        self.mock_embed.assert_not_called()

    def test_invalid_scope_types_rejected(self):

        invalid_scopes = (
            "",
            "1",
            1,
            {},
            [True],
            [0],
            [-1],
            ["1"],
            [None],
        )

        for scope in invalid_scopes:

            with self.subTest(scope=scope):

                with self.assertRaises(RetrievalError):

                    self.retrieve(scope)

        self.mock_embed.assert_not_called()

    def test_failed_document_rejected(self):

        failed = self.create_document(
            "owner-a",
            "Failed document.",
            status="failed",
        )

        with self.assertRaises(RetrievalError):

            self.retrieve([failed.pk])

        self.mock_embed.assert_not_called()

    def test_processing_document_rejected(self):

        processing = self.create_document(
            "owner-a",
            "Processing document.",
            status="processing",
        )

        with self.assertRaises(RetrievalError):

            self.retrieve([processing.pk])

        self.mock_embed.assert_not_called()

    def test_embedding_model_mismatch_rejected(self):

        incompatible = self.create_document(
            "owner-a",
            "Incompatible embedding model.",
            model="another-model",
        )

        with self.assertRaises(RetrievalError):

            self.retrieve([incompatible.pk])

        self.mock_embed.assert_not_called()

    def test_embedding_provider_mismatch_rejected(self):

        incompatible = self.create_document(
            "owner-a",
            "Incompatible embedding provider.",
            provider="openai",
        )

        with self.assertRaises(RetrievalError):

            self.retrieve([incompatible.pk])

        self.mock_embed.assert_not_called()

    def test_scope_applied_before_top_k(self):

        with patch.dict(
            "os.environ",
            {"RAG_TOP_K": "1"},
        ):

            passages = self.retrieve(
                [self.target.pk]
            )

        self.assertEqual(len(passages), 1)

        self.assertEqual(
            passages[0]["document_id"],
            self.target.pk,
        )

    def test_similarity_threshold_preserved(self):

        weak = self.create_document(
            "owner-a",
            "Weak similarity passage.",
            vector=[0.0, 1.0, 0.0],
        )

        self.assertEqual(
            self.retrieve([weak.pk]),
            [],
        )

    def test_missing_owner_rejected(self):

        with self.assertRaises(DocumentScopeError):

            validate_document_scope(
                owner_sub="",
                document_ids=[self.target.pk],
                provider="ollama",
                model="nomic-embed-text",
            )

    def test_scoped_retrieval_does_not_persist(self):

        scoped = self.retrieve(
            [self.target.pk]
        )

        unrestricted = self.retrieve()

        self.assertEqual(len(scoped), 1)

        self.assertEqual(
            len(unrestricted),
            2,
        )
