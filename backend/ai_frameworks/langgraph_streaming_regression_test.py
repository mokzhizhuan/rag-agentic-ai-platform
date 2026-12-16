
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_frameworks.langgraph_agent import runner

from ai_frameworks.langgraph_agent.streaming import (
    stream_graph_events,
)

from ai_frameworks.langgraph_agent.runner import (
    stream_agent,
)

from ai_frameworks.langgraph_agent.persistence.threads import (
    build_thread_id,
)


RUNNER = "ai_frameworks.langgraph_agent.runner"

NODES = "ai_frameworks.langgraph_agent.nodes"

PERSISTENCE = (
    "ai_frameworks.langgraph_agent.persistence.execution"
)


class LangGraphStreamingRegressionTests(SimpleTestCase):

    def test_state_initialized_once(self):

        with patch(
            f"{RUNNER}.create_initial_state",
            wraps=runner.create_initial_state,
        ) as initialize:

            events = list(stream_agent(
                "Calculate 25 * 12",
                "test-owner",
                include_tokens=True,
            ))

        initialize.assert_called_once()

        self.assertEqual(
            events[-1]["data"]["answer"],
            "The result is 300.",
        )

    def test_calculator_streaming_tokens(self):

        events = list(stream_agent(
            "Calculate 25 * 12",
            "test-owner",
            include_tokens=True,
        ))

        tokens = [
            event["token"]
            for event in events
            if "token" in event
        ]

        self.assertEqual(
            "".join(tokens),
            "The result is 300.",
        )

    def test_calculator_node_execution_order(self):

        events = list(stream_agent(
            "Calculate 8 + 2",
            "test-owner",
            include_tokens=True,
        ))

        nodes = [
            event["node"]
            for event in events
            if "node" in event
        ]

        self.assertEqual(
            nodes,
            [
                "initialize",
                "router",
                "calculator",
                "generate",
            ],
        )

    def test_non_token_streaming_mode(self):

        events = list(stream_agent(
            "Calculate 8 + 2",
            "test-owner",
            include_tokens=False,
        ))

        self.assertFalse(
            any("token" in event for event in events)
        )

        self.assertEqual(
            events[-1]["data"]["answer"],
            "The result is 10.",
        )

    @patch(f"{NODES}.stream_with_chain")
    def test_general_generation_streams_tokens(self, generate):

        generate.return_value = iter([
            "Hello",
            " world",
            ".",
        ])

        events = list(stream_agent(
            "Say hello",
            "test-owner",
            include_tokens=True,
        ))

        tokens = [
            event["token"]
            for event in events
            if "token" in event
        ]

        self.assertEqual(
            "".join(tokens),
            "Hello world.",
        )

        self.assertEqual(
            events[-1]["data"]["answer"],
            "Hello world.",
        )

        generate.assert_called_once()

    @patch(f"{NODES}.stream_with_chain")
    def test_normal_conversation_context_preserved(
        self,
        generate,
    ):

        generate.return_value = iter(["Test answer"])

        history = [
            {
                "role": "user",
                "content": "Previous question",
            },
        ]

        list(stream_agent(
            "Continue the conversation",
            "test-owner",
            history=history,
            memory_context="Previous conversation memory",
            include_tokens=True,
        ))

        arguments = generate.call_args.kwargs

        self.assertEqual(
            arguments["history"],
            history,
        )

        self.assertEqual(
            arguments["memory_context"],
            "Previous conversation memory",
        )

    @patch(f"{NODES}.stream_with_chain")
    @patch(f"{NODES}.knowledge_search")
    def test_empty_retrieval_skips_model(
        self,
        retrieve,
        generate,
    ):

        retrieve.return_value = []

        events = list(stream_agent(
            "What does Keycloak provide?",
            "test-owner",
            mode="rag",
            include_tokens=True,
        ))

        generate.assert_not_called()

        self.assertEqual(
            events[-1]["data"]["answer"],
            "I could not find enough information "
            "in your uploaded documents to answer that.",
        )

    @patch(f"{NODES}.stream_with_chain")
    @patch(f"{NODES}.knowledge_search")
    def test_scoped_graph_execution(
        self,
        retrieve,
        generate,
    ):

        passages = [
            {
                "document_id": 2,
                "filename": "langchain-test.txt",
                "page": None,
                "chunk_index": 0,
                "similarity": 0.9,
                "text": "Keycloak provides authentication.",
            },
        ]

        retrieve.return_value = passages

        generate.return_value = iter([
            "Keycloak provides authentication. [1]",
        ])

        events = list(stream_agent(
            "What does Keycloak provide?",
            "test-owner",
            mode="rag",
            document_ids=[2],
            include_tokens=True,
        ))

        retrieve.assert_called_once_with(
            "What does Keycloak provide?",
            "test-owner",
            document_ids=[2],
        )

        self.assertEqual(
            generate.call_args.kwargs["passages"],
            passages,
        )

        self.assertEqual(
            events[-1]["data"]["answer"],
            "Keycloak provides authentication. [1]",
        )

    @patch(f"{NODES}.stream_with_chain")
    @patch(f"{NODES}.knowledge_search")
    def test_scope_does_not_leak_into_next_execution(
        self,
        retrieve,
        generate,
    ):

        retrieve.return_value = []

        list(stream_agent(
            "First question",
            "test-owner",
            mode="rag",
            document_ids=[2],
        ))

        list(stream_agent(
            "Second question",
            "test-owner",
            mode="rag",
        ))

        self.assertEqual(retrieve.call_count, 2)

        self.assertEqual(
            retrieve.call_args_list[0].kwargs,
            {"document_ids": [2]},
        )

        self.assertEqual(
            retrieve.call_args_list[1].kwargs,
            {},
        )

        generate.assert_not_called()

    def test_application_streaming_event_format(self):

        events = list(stream_graph_events(
            "Calculate 25 * 12",
            "test-owner",
        ))

        tokens = [
            event["payload"]["text"]
            for event in events
            if event["type"] == "token"
        ]

        self.assertEqual(
            "".join(tokens),
            "The result is 300.",
        )

        answers = [
            event["payload"]
            for event in events
            if event["type"] == "graph_answer"
        ]

        self.assertEqual(len(answers), 1)

        self.assertEqual(
            answers[0]["answer"],
            "The result is 300.",
        )

    def test_application_route_event(self):

        events = list(stream_graph_events(
            "Calculate 8 + 2",
            "test-owner",
        ))

        routes = [
            event["payload"]["route"]
            for event in events
            if event["type"] == "graph_route"
        ]

        self.assertEqual(routes, ["calculator"])

    @patch(f"{PERSISTENCE}.stream_persistent")
    @patch(f"{RUNNER}.agent_graph")
    def test_persistent_execution_delegation(
        self,
        graph,
        persistent,
    ):

        persistent.return_value = iter([
            {"token": "Persistent answer"},
        ])

        events = list(stream_agent(
            "Test question",
            "test-owner",
            thread_id="synthetic-thread",
            include_tokens=True,
        ))

        persistent.assert_called_once()

        state, thread_id, include_tokens = (
            persistent.call_args.args
        )

        self.assertEqual(
            state["owner_sub"],
            "test-owner",
        )

        self.assertNotIn("document_ids", state)

        self.assertEqual(
            thread_id,
            "synthetic-thread",
        )

        self.assertTrue(include_tokens)

        graph.stream.assert_not_called()

        self.assertEqual(
            events,
            [{"token": "Persistent answer"}],
        )

    @patch(f"{PERSISTENCE}.stream_persistent")
    def test_persistent_history_and_memory_preserved(
        self,
        persistent,
    ):

        persistent.return_value = iter([])

        history = [
            {"content": "Previous conversation"},
        ]

        list(stream_agent(
            "Continue conversation",
            "test-owner",
            history=history,
            memory_context="Test memory",
            thread_id="synthetic-thread",
        ))

        state = persistent.call_args.args[0]

        self.assertEqual(state["history"], history)

        self.assertEqual(
            state["memory_context"],
            "Test memory",
        )

    @patch(f"{PERSISTENCE}.stream_persistent")
    def test_scoped_persistence_rejected(self, persistent):

        with self.assertRaisesRegex(
            ValueError,
            "persistent threads",
        ):

            list(stream_agent(
                "Test question",
                "test-owner",
                mode="rag",
                document_ids=[2],
                thread_id="synthetic-thread",
            ))

        persistent.assert_not_called()

    def test_thread_identity_is_owner_isolated(self):

        thread_a = build_thread_id(
            "owner-a",
            "conversation-1",
        )

        thread_b = build_thread_id(
            "owner-b",
            "conversation-1",
        )

        self.assertNotEqual(thread_a, thread_b)

        self.assertEqual(
            thread_a,
            build_thread_id(
                "owner-a",
                "conversation-1",
            ),
        )

    def test_thread_identity_is_conversation_isolated(self):

        self.assertNotEqual(
            build_thread_id("owner-a", "conversation-1"),
            build_thread_id("owner-a", "conversation-2"),
        )
