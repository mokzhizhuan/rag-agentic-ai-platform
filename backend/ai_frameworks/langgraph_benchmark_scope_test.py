
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_frameworks import langchain_benchmark_scope_test

from ai_frameworks.langgraph_agent.tools import (
    knowledge_search,
)

from ai_frameworks.langgraph_agent.nodes import (
    knowledge_node,
)

from ai_frameworks.langgraph_agent.runner import (
    stream_agent,
)

from ai_frameworks.benchmarks.langgraph_runner import (
    run_langgraph_benchmark,
)

from ai_frameworks.benchmarks.runner import (
    _run_benchmark,
)

from knowledge.document_scope import DocumentScopeError


RUNNER = "ai_frameworks.benchmarks.runner"

GRAPH_RUNNER = (
    "ai_frameworks.langgraph_agent.runner"
)

GRAPH_BENCHMARK = (
    "ai_frameworks.benchmarks.langgraph_runner"
)

GRAPH_NODES = (
    "ai_frameworks.langgraph_agent.nodes"
)

GRAPH_TOOLS = (
    "ai_frameworks.langgraph_agent.tools"
)


class LangGraphRetrievalScopeTests(
    langchain_benchmark_scope_test.LangChainRetrievalScopeTests
):

    def retrieve(self, document_ids=None):

        return knowledge_search(
            "What does Keycloak provide?",
            "owner-a",
            document_ids=document_ids,
        )


class LangGraphScopeTests(SimpleTestCase):

    def make_state(self, **kwargs):

        state = {
            "question": "What does Keycloak provide?",
            "owner_sub": "test-owner",
            "execution_path": [
                "initialize",
                "router",
            ],
        }

        state.update(kwargs)

        return state

    @patch(f"{GRAPH_NODES}.knowledge_search")
    def test_node_forwards_scope(self, search):

        search.return_value = []

        knowledge_node(
            self.make_state(document_ids=[123])
        )

        search.assert_called_once_with(
            "What does Keycloak provide?",
            "test-owner",
            document_ids=[123],
        )

    @patch(f"{GRAPH_NODES}.knowledge_search")
    def test_default_node_unchanged(self, search):

        search.return_value = []

        knowledge_node(self.make_state())

        search.assert_called_once_with(
            "What does Keycloak provide?",
            "test-owner",
        )

    @patch(f"{GRAPH_NODES}.knowledge_search")
    def test_empty_scope_not_ignored(self, search):

        search.side_effect = DocumentScopeError(
            "Document scope cannot be empty."
        )

        with self.assertRaises(DocumentScopeError):

            knowledge_node(
                self.make_state(document_ids=[])
            )

        search.assert_called_once_with(
            "What does Keycloak provide?",
            "test-owner",
            document_ids=[],
        )

    @patch(f"{GRAPH_NODES}.knowledge_search")
    def test_node_rejects_scope_with_attachments(
        self,
        search,
    ):

        state = self.make_state(
            document_ids=[123],
            attachment_passages=[{
                "text": "Unscoped evidence."
            }],
        )

        with self.assertRaisesRegex(
            ValueError,
            "attachment passages",
        ):

            knowledge_node(state)

        search.assert_not_called()

    @patch(f"{GRAPH_TOOLS}.retrieve_passages")
    def test_tool_forwards_scope(self, retrieve):

        retrieve.return_value = []

        knowledge_search(
            "Test question",
            "test-owner",
            document_ids=[123],
        )

        retrieve.assert_called_once_with(
            "Test question",
            "test-owner",
            document_ids=[123],
        )

    @patch(f"{GRAPH_RUNNER}.agent_graph")
    def test_scope_requires_rag_mode(self, graph):

        with self.assertRaisesRegex(
            ValueError,
            "requires RAG mode",
        ):

            list(stream_agent(
                "Test question",
                "test-owner",
                mode="auto",
                document_ids=[123],
            ))

        graph.stream.assert_not_called()

    @patch(f"{GRAPH_RUNNER}.agent_graph")
    def test_scope_rejects_persistent_thread(
        self,
        graph,
    ):

        with self.assertRaisesRegex(
            ValueError,
            "persistent threads",
        ):

            list(stream_agent(
                "Test question",
                "test-owner",
                mode="rag",
                thread_id="test-thread",
                document_ids=[123],
            ))

        graph.stream.assert_not_called()

    @patch(f"{GRAPH_RUNNER}.agent_graph")
    def test_scope_rejects_attachments(self, graph):

        with self.assertRaisesRegex(
            ValueError,
            "attachment passages",
        ):

            list(stream_agent(
                "Test question",
                "test-owner",
                mode="rag",
                attachment_passages=[
                    {"text": "Other evidence"}
                ],
                document_ids=[123],
            ))

        graph.stream.assert_not_called()

    @patch(f"{GRAPH_RUNNER}.agent_graph")
    def test_scope_rejects_memory(self, graph):

        with self.assertRaisesRegex(
            ValueError,
            "conversation memory",
        ):

            list(stream_agent(
                "Test question",
                "test-owner",
                mode="rag",
                memory_context="Previous answer",
                document_ids=[123],
            ))

        graph.stream.assert_not_called()

    @patch(f"{GRAPH_RUNNER}.agent_graph")
    def test_graph_receives_scope(self, graph):

        graph.stream.return_value = iter([])

        list(stream_agent(
            "Test question",
            "test-owner",
            mode="rag",
            document_ids=[123],
        ))

        graph.stream.assert_called_once()

        state = graph.stream.call_args.args[0]

        self.assertEqual(
            state["document_ids"],
            [123],
        )

    @patch(f"{GRAPH_RUNNER}.agent_graph")
    def test_default_graph_has_no_scope(self, graph):

        graph.stream.return_value = iter([])

        list(stream_agent(
            "Test question",
            "test-owner",
            mode="rag",
        ))

        state = graph.stream.call_args.args[0]

        self.assertIsNone(
            state.get("document_ids")
        )

    @patch(f"{GRAPH_BENCHMARK}.stream_agent")
    def test_benchmark_forwards_scope(self, stream):

        stream.return_value = iter([
            {
                "node": "router",
                "data": {
                    "route": "knowledge_search",
                },
            },
            {
                "node": "knowledge_search",
                "data": {
                    "passages": [],
                },
            },
            {
                "node": "generate",
                "data": {
                    "answer": "Insufficient evidence.",
                },
            },
        ])

        result = run_langgraph_benchmark(
            "Test question",
            "test-owner",
            capture_context=True,
            document_ids=[123],
        )

        self.assertEqual(
            stream.call_args.kwargs["document_ids"],
            [123],
        )

        self.assertEqual(
            result["retrieved_contexts"],
            [],
        )

    @patch(f"{GRAPH_BENCHMARK}.stream_agent")
    def test_benchmark_requires_capture(self, stream):

        with self.assertRaisesRegex(
            ValueError,
            "internal evaluation capture",
        ):

            run_langgraph_benchmark(
                "Test question",
                "test-owner",
                capture_context=False,
                document_ids=[123],
            )

        stream.assert_not_called()

    @patch(f"{RUNNER}.run_langgraph_benchmark")
    def test_dispatcher_forwards_scope(self, benchmark):

        benchmark.return_value = {
            "engine": "langgraph",
        }

        _run_benchmark(
            "Test question",
            "test-owner",
            "langgraph",
            capture_context=True,
            document_ids=[123],
        )

        benchmark.assert_called_once_with(
            "Test question",
            "test-owner",
            "ollama",
            capture_context=True,
            document_ids=[123],
        )

    @patch(f"{RUNNER}.run_langgraph_benchmark")
    def test_default_dispatcher_unchanged(
        self,
        benchmark,
    ):

        benchmark.return_value = {
            "engine": "langgraph",
        }

        _run_benchmark(
            "Test question",
            "test-owner",
            "langgraph",
        )

        benchmark.assert_called_once_with(
            "Test question",
            "test-owner",
            "ollama",
            capture_context=False,
        )

    @patch(f"{RUNNER}.run_langgraph_benchmark")
    def test_dispatcher_requires_capture(
        self,
        benchmark,
    ):

        with self.assertRaisesRegex(
            ValueError,
            "internal evaluation capture",
        ):

            _run_benchmark(
                "Test question",
                "test-owner",
                "langgraph",
                capture_context=False,
                document_ids=[123],
            )

        benchmark.assert_not_called()
