
from unittest.mock import patch

from django.test import TestCase, SimpleTestCase

from knowledge.models import (
    KnowledgeDocument,
    KnowledgeChunk,
)

from knowledge.document_scope import DocumentScopeError

from ai_frameworks.benchmarks.runner import (
    custom_retrieve,
    _run_benchmark,
)


RUNNER = "ai_frameworks.benchmarks.runner"


class CustomRetrievalScopeTests(TestCase):

    def setUp(self):

        config_patch = patch(
            f"{RUNNER}.config",
            return_value=(
                "ollama",
                "nomic-embed-text",
            ),
        )

        config_patch.start()
        self.addCleanup(config_patch.stop)

        embed_patch = patch(
            f"{RUNNER}.embed",
            return_value=[[1.0, 0.0, 0.0]],
        )

        self.mock_embed = embed_patch.start()
        self.addCleanup(embed_patch.stop)

        env_patch = patch.dict(
            "os.environ",
            {
                "RAG_TOP_K": "2",
                "RAG_MIN_SIMILARITY": "0.15",
            },
        )

        env_patch.start()
        self.addCleanup(env_patch.stop)

        self.target = self.create_document(
            "owner-a",
            "Keycloak provides authentication.",
            [0.8, 0.6, 0.0],
        )

        self.unrelated = self.create_document(
            "owner-a",
            "Unrelated authorized document.",
            [1.0, 0.0, 0.0],
        )

        self.foreign = self.create_document(
            "owner-b",
            "Private Owner B document.",
            [1.0, 0.0, 0.0],
        )

    def create_document(
        self,
        owner,
        text,
        vector,
        status="ready",
        model="nomic-embed-text",
        provider="ollama",
    ):

        document = KnowledgeDocument.objects.create(
            owner_sub=owner,
            filename="custom-scope-test.txt",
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
            embedding=vector,
        )

        return document

    def retrieve(self, document_ids=None):

        return custom_retrieve(
            "What does Keycloak provide?",
            "owner-a",
            document_ids=document_ids,
        )

    def test_default_owner_retrieval(self):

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

        with self.assertRaises(DocumentScopeError):

            self.retrieve([self.foreign.pk])

        self.mock_embed.assert_not_called()

    def test_mixed_owner_scope_rejected(self):

        with self.assertRaises(DocumentScopeError):

            self.retrieve([
                self.target.pk,
                self.foreign.pk,
            ])

        self.mock_embed.assert_not_called()

    def test_empty_scope_rejected(self):

        with self.assertRaises(DocumentScopeError):

            self.retrieve([])

        self.mock_embed.assert_not_called()

    def test_nonexistent_scope_rejected(self):

        with self.assertRaises(DocumentScopeError):

            self.retrieve([999999999])

        self.mock_embed.assert_not_called()

    def test_scope_before_top_k(self):

        with patch.dict(
            "os.environ",
            {"RAG_TOP_K": "1"},
        ):

            passages = self.retrieve(
                [self.target.pk]
            )

        self.assertEqual(
            passages[0]["document_id"],
            self.target.pk,
        )

    def test_scope_does_not_persist(self):

        scoped = self.retrieve(
            [self.target.pk]
        )

        normal = self.retrieve()

        self.assertEqual(len(scoped), 1)
        self.assertEqual(len(normal), 2)

    def test_incompatible_embedding_rejected(self):

        incompatible = self.create_document(
            "owner-a",
            "Incompatible embedding.",
            [1.0, 0.0, 0.0],
            model="another-model",
        )

        with self.assertRaises(DocumentScopeError):

            self.retrieve([incompatible.pk])

        self.mock_embed.assert_not_called()

    def test_unready_document_rejected(self):

        unready = self.create_document(
            "owner-a",
            "Unready document.",
            [1.0, 0.0, 0.0],
            status="processing",
        )

        with self.assertRaises(DocumentScopeError):

            self.retrieve([unready.pk])

        self.mock_embed.assert_not_called()

    def test_similarity_threshold_preserved(self):

        weak = self.create_document(
            "owner-a",
            "Weak similarity passage.",
            [0.0, 1.0, 0.0],
        )

        self.assertEqual(
            self.retrieve([weak.pk]),
            [],
        )


class CustomScopeDispatcherTests(SimpleTestCase):

    @patch(f"{RUNNER}.custom_retrieve")
    def test_scoped_custom_forwarding(
        self,
        mocked_retrieve,
    ):

        mocked_retrieve.return_value = []

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "custom",
            capture_context=True,
            document_ids=[123],
        )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
            document_ids=[123],
        )

        self.assertEqual(result["engine"], "custom")
        self.assertEqual(result["retrieved_contexts"], [])

    @patch(f"{RUNNER}.custom_retrieve")
    def test_default_custom_unchanged(
        self,
        mocked_retrieve,
    ):

        mocked_retrieve.return_value = []

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "custom",
        )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
        )

        self.assertNotIn(
            "retrieved_contexts",
            result,
        )

    @patch(f"{RUNNER}.custom_retrieve")
    def test_scope_requires_internal_capture(
        self,
        mocked_retrieve,
    ):

        with self.assertRaisesRegex(
            ValueError,
            "internal evaluation capture",
        ):

            _run_benchmark(
                "Test question",
                "test-owner",
                "custom",
                capture_context=False,
                document_ids=[123],
            )

        mocked_retrieve.assert_not_called()

    @patch(f"{RUNNER}.custom_retrieve")
    def test_empty_scope_forwarded(
        self,
        mocked_retrieve,
    ):

        mocked_retrieve.side_effect = DocumentScopeError(
            "Document scope cannot be empty."
        )

        with self.assertRaises(DocumentScopeError):

            _run_benchmark(
                "Test question",
                "test-owner",
                "custom",
                capture_context=True,
                document_ids=[],
            )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
            document_ids=[],
        )
