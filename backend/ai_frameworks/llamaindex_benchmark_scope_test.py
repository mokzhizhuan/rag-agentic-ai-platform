
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_frameworks import langchain_benchmark_scope_test

from ai_frameworks.llamaindex_rag import (
    retrieve_passages,
    retrieve_nodes,
    DjangoLlamaIndexRetriever,
)

from ai_frameworks.benchmarks.runner import (
    _run_benchmark,
)

from knowledge.document_scope import DocumentScopeError

from llama_index.core.schema import (
    TextNode,
    NodeWithScore,
)


RUNNER = "ai_frameworks.benchmarks.runner"
LLAMAINDEX = "ai_frameworks.llamaindex_rag"


class LlamaIndexRetrievalScopeTests(
    langchain_benchmark_scope_test.LangChainRetrievalScopeTests
):

    def setUp(self):

        super().setUp()

        config_patch = patch(
            f"{LLAMAINDEX}.config",
            return_value=(
                "ollama",
                "nomic-embed-text",
            ),
        )

        config_patch.start()
        self.addCleanup(config_patch.stop)

        embed_patch = patch(
            f"{LLAMAINDEX}.embed_query",
            return_value=[1.0, 0.0, 0.0],
        )

        self.mock_embed = embed_patch.start()
        self.addCleanup(embed_patch.stop)

    def retrieve(self, document_ids=None):

        return retrieve_passages(
            "What does Keycloak provide?",
            "owner-a",
            document_ids=document_ids,
        )

    def test_native_llamaindex_nodes_preserved(self):

        nodes = retrieve_nodes(
            "What does Keycloak provide?",
            "owner-a",
            document_ids=[self.target.pk],
        )

        self.assertEqual(len(nodes), 1)

        self.assertIsInstance(
            nodes[0],
            NodeWithScore,
        )

        self.assertIsInstance(
            nodes[0].node,
            TextNode,
        )

        self.assertEqual(
            nodes[0].node.metadata["document_id"],
            self.target.pk,
        )

        self.assertIsNotNone(nodes[0].score)

    def test_direct_retriever_scope(self):

        retriever = DjangoLlamaIndexRetriever(
            owner_sub="owner-a",
            top_k=2,
            min_similarity=0.15,
            document_ids=[self.target.pk],
        )

        nodes = retriever.retrieve(
            "What does Keycloak provide?"
        )

        self.assertEqual(len(nodes), 1)

        self.assertEqual(
            nodes[0].node.metadata["document_id"],
            self.target.pk,
        )


class LlamaIndexScopeDispatcherTests(SimpleTestCase):

    @patch(f"{RUNNER}.llamaindex_retrieve_passages")
    def test_scoped_llamaindex_forwarding(
        self,
        mocked_retrieve,
    ):

        mocked_retrieve.return_value = []

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "llamaindex",
            capture_context=True,
            document_ids=[123],
        )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
            document_ids=[123],
        )

        self.assertEqual(
            result["engine"],
            "llamaindex",
        )

        self.assertEqual(
            result["retrieved_contexts"],
            [],
        )

    @patch(f"{RUNNER}.llamaindex_retrieve_passages")
    def test_default_llamaindex_unchanged(
        self,
        mocked_retrieve,
    ):

        mocked_retrieve.return_value = []

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "llamaindex",
        )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
        )

        self.assertNotIn(
            "retrieved_contexts",
            result,
        )

    @patch(f"{RUNNER}.llamaindex_retrieve_passages")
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
                "llamaindex",
                capture_context=False,
                document_ids=[123],
            )

        mocked_retrieve.assert_not_called()

    @patch(f"{RUNNER}.llamaindex_retrieve_passages")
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
                "llamaindex",
                capture_context=True,
                document_ids=[],
            )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
            document_ids=[],
        )
