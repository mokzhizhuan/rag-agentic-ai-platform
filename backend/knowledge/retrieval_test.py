
from unittest.mock import patch

from django.test import TestCase

from knowledge.models import (
    KnowledgeDocument,
    KnowledgeChunk,
)

from knowledge.retrieval import (
    RetrievalError,
    retrieve_passages,
)


MODULE = "knowledge.retrieval"


class OwnerIsolatedRetrievalTests(TestCase):

    def setUp(self):

        self.config_patch = patch(
            f"{MODULE}.config",
            return_value=(
                "ollama",
                "nomic-embed-text",
            ),
        )

        self.mock_config = self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

        self.embed_patch = patch(
            f"{MODULE}.embed",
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

    def create_document(
        self,
        owner,
        text,
        vector=None,
        status="ready",
        provider="ollama",
        model="nomic-embed-text",
    ):

        if vector is None:
            vector = [1.0, 0.0, 0.0]

        document = KnowledgeDocument.objects.create(
            owner_sub=owner,
            filename="synthetic-test.txt",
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

    def test_owner_a_cannot_retrieve_owner_b(self):

        own = self.create_document(
            "owner-a",
            "Owner A uses PostgreSQL.",
            vector=[0.8, 0.6, 0.0],
        )

        # Owner B has a higher similarity score.
        self.create_document(
            "owner-b",
            "PRIVATE-B: Owner B uses MongoDB.",
        )

        passages = retrieve_passages(
            "Which database is used?",
            "owner-a",
        )

        self.assertEqual(len(passages), 1)

        self.assertEqual(
            passages[0]["document_id"],
            own.pk,
        )

        self.assertNotIn(
            "PRIVATE-B",
            str(passages),
        )

    def test_owner_b_cannot_retrieve_owner_a(self):

        self.create_document(
            "owner-a",
            "PRIVATE-A: Owner A information.",
        )

        own = self.create_document(
            "owner-b",
            "Owner B information.",
        )

        passages = retrieve_passages(
            "Retrieve information.",
            "owner-b",
        )

        self.assertEqual(len(passages), 1)

        self.assertEqual(
            passages[0]["document_id"],
            own.pk,
        )

        self.assertNotIn(
            "PRIVATE-A",
            str(passages),
        )

    def test_owner_without_documents(self):

        self.create_document(
            "owner-b",
            "PRIVATE-B information.",
        )

        passages = retrieve_passages(
            "Retrieve information.",
            "owner-a",
        )

        self.assertEqual(passages, [])
        self.mock_embed.assert_not_called()

    def test_failed_documents_excluded(self):

        self.create_document(
            "owner-a",
            "Failed document.",
            status="failed",
        )

        self.assertEqual(
            retrieve_passages("Find data.", "owner-a"),
            [],
        )

        self.mock_embed.assert_not_called()

    def test_processing_documents_excluded(self):

        self.create_document(
            "owner-a",
            "Processing document.",
            status="processing",
        )

        self.assertEqual(
            retrieve_passages("Find data.", "owner-a"),
            [],
        )

        self.mock_embed.assert_not_called()

    def test_embedding_model_mismatch_excluded(self):

        self.create_document(
            "owner-a",
            "Different embedding model.",
            model="another-model",
        )

        self.assertEqual(
            retrieve_passages("Find data.", "owner-a"),
            [],
        )

        self.mock_embed.assert_not_called()

    def test_embedding_provider_mismatch_excluded(self):

        self.create_document(
            "owner-a",
            "Different provider.",
            provider="openai",
        )

        self.assertEqual(
            retrieve_passages("Find data.", "owner-a"),
            [],
        )

        self.mock_embed.assert_not_called()

    def test_similarity_threshold(self):

        self.create_document(
            "owner-a",
            "Irrelevant document.",
            vector=[0.0, 1.0, 0.0],
        )

        self.assertEqual(
            retrieve_passages("Find data.", "owner-a"),
            [],
        )

    def test_top_k_limit(self):

        for index in range(3):

            self.create_document(
                "owner-a",
                f"Document {index}",
            )

        passages = retrieve_passages(
            "Find documents.",
            "owner-a",
        )

        self.assertEqual(len(passages), 2)

    def test_empty_owner_rejected(self):

        with self.assertRaises(RetrievalError):

            retrieve_passages(
                "Find documents.",
                "",
            )

        self.mock_embed.assert_not_called()

    def test_invalid_question_rejected(self):

        for question in (
            None, 123, "", " ", "a", "x" * 1001
        ):

            with self.subTest(question=question):

                with self.assertRaises(RetrievalError):

                    retrieve_passages(
                        question,
                        "owner-a",
                    )

        self.mock_embed.assert_not_called()

    def test_nonlocal_embedding_provider_rejected(self):

        self.mock_config.return_value = (
            "openai",
            "text-embedding-3-small",
        )

        with self.assertRaises(RetrievalError):

            retrieve_passages(
                "Find documents.",
                "owner-a",
            )

        self.mock_embed.assert_not_called()

    def test_invalid_retrieval_configuration(self):

        invalid_settings = (
            {"RAG_TOP_K": "0"},
            {"RAG_TOP_K": "21"},
            {"RAG_TOP_K": "invalid"},
            {"RAG_MIN_SIMILARITY": "nan"},
            {"RAG_MIN_SIMILARITY": "inf"},
            {"RAG_MIN_SIMILARITY": "2"},
        )

        for settings in invalid_settings:

            with self.subTest(settings=settings):

                with patch.dict("os.environ", settings):

                    with self.assertRaises(RetrievalError):

                        retrieve_passages(
                            "Find data.",
                            "owner-a",
                        )

        self.mock_embed.assert_not_called()

    def test_invalid_embedding_rejected(self):

        self.create_document(
            "owner-a",
            "Synthetic document.",
        )

        for vector in (
            [],
            [0.0, 0.0, 0.0],
            [float("nan"), 0.0, 0.0],
        ):

            with self.subTest(vector=vector):

                self.mock_embed.return_value = [vector]

                with self.assertRaises(RetrievalError):

                    retrieve_passages(
                        "Find data.",
                        "owner-a",
                    )
