
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_frameworks import custom_benchmark_scope_test
from ai_frameworks.langchain_rag import retrieve_passages

from ai_frameworks.benchmarks.runner import (
    _run_benchmark,
)

from knowledge.document_scope import DocumentScopeError


RUNNER = "ai_frameworks.benchmarks.runner"
LANGCHAIN = "ai_frameworks.langchain_rag"


class LangChainRetrievalScopeTests(
    custom_benchmark_scope_test.CustomRetrievalScopeTests
):

    def setUp(self):

        super().setUp()

        config_patch = patch(
            f"{LANGCHAIN}.config",
            return_value=(
                "ollama",
                "nomic-embed-text",
            ),
        )

        config_patch.start()
        self.addCleanup(config_patch.stop)

        embed_patch = patch(
            f"{LANGCHAIN}.embed_query",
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

    def test_invalid_scope_types_not_coerced(self):

        invalid_scopes = (
            [True],
            ["1"],
            [0],
            [-1],
            "1",
            1,
            {},
            [None],
        )

        for scope in invalid_scopes:

            with self.subTest(scope=scope):

                with self.assertRaises(DocumentScopeError):

                    self.retrieve(scope)

        self.mock_embed.assert_not_called()

    def test_duplicate_scope_rejected(self):

        with self.assertRaises(DocumentScopeError):

            self.retrieve([
                self.target.pk,
                self.target.pk,
            ])

        self.mock_embed.assert_not_called()


class LangChainScopeDispatcherTests(SimpleTestCase):

    @patch(f"{RUNNER}.langchain_retrieve_passages")
    def test_scoped_langchain_forwarding(
        self,
        mocked_retrieve,
    ):

        mocked_retrieve.return_value = []

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "langchain",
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
            "langchain",
        )

        self.assertEqual(
            result["retrieved_contexts"],
            [],
        )

    @patch(f"{RUNNER}.langchain_retrieve_passages")
    def test_default_langchain_unchanged(
        self,
        mocked_retrieve,
    ):

        mocked_retrieve.return_value = []

        result = _run_benchmark(
            "Test question",
            "test-owner",
            "langchain",
        )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
        )

        self.assertNotIn(
            "retrieved_contexts",
            result,
        )

    @patch(f"{RUNNER}.langchain_retrieve_passages")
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
                "langchain",
                capture_context=False,
                document_ids=[123],
            )

        mocked_retrieve.assert_not_called()

    @patch(f"{RUNNER}.langchain_retrieve_passages")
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
                "langchain",
                capture_context=True,
                document_ids=[],
            )

        mocked_retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
            document_ids=[],
        )
