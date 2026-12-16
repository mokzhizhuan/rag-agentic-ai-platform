
import unittest

from unittest.mock import patch

from django.test import TestCase

from knowledge.models import (
    KnowledgeDocument,
    KnowledgeChunk,
)

from ai_frameworks.llamaindex_rag import (
    DjangoLlamaIndexRetriever,
    LlamaIndexRAGError,
    nodes_to_passages,
)


VECTOR_A = [1.0, 0.0] + [0.0] * 766
VECTOR_B = [0.0, 1.0] + [0.0] * 766

CONFIG = ("ollama", "nomic-embed-text")


class LlamaIndexRetrieverTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.owner_a = "test-owner-a"
        cls.owner_b = "test-owner-b"

        def create_document(
            owner,
            filename,
            vector,
            status="ready",
            provider="ollama",
            model="nomic-embed-text",
        ):
            doc = KnowledgeDocument.objects.create(
                owner_sub=owner,
                filename=filename,
                byte_size=100,
                status=status,
                chunk_count=1,
                embedding_provider=provider,
                embedding_model=model,
                ingestion_engine="llamaindex",
            )

            KnowledgeChunk.objects.create(
                document=doc,
                index=0,
                page=None,
                text=f"Test content from {filename}",
                embedding=vector,
            )

            return doc

        cls.doc_a = create_document(
            cls.owner_a,
            "owner-a.txt",
            VECTOR_A,
        )

        cls.doc_b = create_document(
            cls.owner_b,
            "owner-b.txt",
            VECTOR_A,
        )

        cls.unrelated_doc = create_document(
            cls.owner_a,
            "unrelated.txt",
            VECTOR_B,
        )

        cls.failed_doc = create_document(
            cls.owner_a,
            "failed.txt",
            VECTOR_A,
            status="failed",
        )

        cls.other_model_doc = create_document(
            cls.owner_a,
            "different-model.txt",
            VECTOR_A,
            model="different-model",
        )

        cls.other_provider_doc = create_document(
            cls.owner_a,
            "different-provider.txt",
            VECTOR_A,
            provider="openai",
        )

    def get_passages(
        self,
        owner,
        top_k=10,
        threshold=0.15,
    ):
        with patch(
            "ai_frameworks.llamaindex_rag.config",
            return_value=CONFIG,
        ), patch(
            "ai_frameworks.llamaindex_rag.embed_query",
            return_value=VECTOR_A,
        ):
            retriever = DjangoLlamaIndexRetriever(
                owner_sub=owner,
                top_k=top_k,
                min_similarity=threshold,
            )

            return nodes_to_passages(
                retriever.retrieve("Test question")
            )

    def test_owner_a_isolation(self):

        passages = self.get_passages(
            self.owner_a
        )

        ids = [
            p["document_id"]
            for p in passages
        ]

        self.assertIn(self.doc_a.pk, ids)
        self.assertNotIn(self.doc_b.pk, ids)

    def test_owner_b_isolation(self):

        passages = self.get_passages(
            self.owner_b
        )

        self.assertEqual(
            len(passages),
            1,
        )

        self.assertEqual(
            passages[0]["document_id"],
            self.doc_b.pk,
        )

    def test_failed_documents_excluded(self):

        passages = self.get_passages(
            self.owner_a
        )

        self.assertNotIn(
            self.failed_doc.pk,
            [p["document_id"] for p in passages],
        )

    def test_other_embedding_model_excluded(self):

        passages = self.get_passages(
            self.owner_a
        )

        self.assertNotIn(
            self.other_model_doc.pk,
            [p["document_id"] for p in passages],
        )

    def test_other_embedding_provider_excluded(self):

        passages = self.get_passages(
            self.owner_a
        )

        self.assertNotIn(
            self.other_provider_doc.pk,
            [p["document_id"] for p in passages],
        )

    def test_similarity_threshold(self):

        passages = self.get_passages(
            self.owner_a,
            threshold=0.5,
        )

        self.assertNotIn(
            self.unrelated_doc.pk,
            [p["document_id"] for p in passages],
        )

        self.assertTrue(
            all(
                p["similarity"] >= 0.5
                for p in passages
            )
        )

    def test_top_k_limit(self):

        passages = self.get_passages(
            self.owner_a,
            top_k=1,
            threshold=-1.0,
        )

        self.assertEqual(len(passages), 1)

        self.assertEqual(
            passages[0]["document_id"],
            self.doc_a.pk,
        )

    def test_passage_metadata(self):

        passage = self.get_passages(
            self.owner_a
        )[0]

        self.assertEqual(
            passage["filename"],
            "owner-a.txt",
        )

        self.assertEqual(
            passage["chunk_index"],
            0,
        )

        self.assertAlmostEqual(
            passage["similarity"],
            1.0,
        )

        self.assertEqual(
            passage["text"],
            "Test content from owner-a.txt",
        )

    def test_unknown_owner(self):

        with patch(
            "ai_frameworks.llamaindex_rag.config",
            return_value=CONFIG,
        ), patch(
            "ai_frameworks.llamaindex_rag.embed_query"
        ) as mocked_embed:

            retriever = DjangoLlamaIndexRetriever(
                owner_sub="unknown-test-owner",
            )

            self.assertEqual(
                retriever.retrieve("Test question"),
                [],
            )

            mocked_embed.assert_not_called()

    def test_empty_owner(self):

        with self.assertRaises(LlamaIndexRAGError):
            DjangoLlamaIndexRetriever(
                owner_sub=""
            )

    def test_invalid_threshold(self):

        with self.assertRaises(LlamaIndexRAGError):
            DjangoLlamaIndexRetriever(
                owner_sub=self.owner_a,
                min_similarity=1.5,
            )

    def test_unsupported_provider(self):

        with patch(
            "ai_frameworks.llamaindex_rag.config",
            return_value=(
                "openai",
                "text-embedding-3-small",
            ),
        ):
            retriever = DjangoLlamaIndexRetriever(
                owner_sub=self.owner_a,
            )

            with self.assertRaises(LlamaIndexRAGError):
                retriever.retrieve("Test question")
