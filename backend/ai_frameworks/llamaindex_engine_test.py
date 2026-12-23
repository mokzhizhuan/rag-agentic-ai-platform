 
import json
import unittest

from types import SimpleNamespace
from unittest.mock import patch

from ai_frameworks.llamaindex_engine import (
    LlamaIndexEngineError,
    get_llamaindex_model,
    stream_with_llamaindex,
    generate_with_llamaindex,
)

from ai_frameworks.llamaindex_prompts import (
    build_llamaindex_messages,
)


PASSAGES = [
    {
        "document_id": 5,
        "filename": "test.txt",
        "page": None,
        "chunk_index": 0,
        "text": "NodeWithScore combines a node "
                "with its relevance score.",
        "similarity": 0.9,
    }
]


class LlamaIndexEngineTests(unittest.TestCase):

    def test_grounded_prompt(self):

        messages = build_llamaindex_messages(
            "What is NodeWithScore?",
            PASSAGES,
            [],
        )

        self.assertEqual(
            messages[0].role.value,
            "system",
        )

        # Sources are untrusted data and stay out of the system message.
        self.assertNotIn(
            PASSAGES[0]["text"],
            messages[0].content,
        )

        payload = json.loads(messages[-1].content)

        self.assertEqual(
            payload["question"],
            "What is NodeWithScore?",
        )

        source = payload["source_passages"][0]

        self.assertEqual(
            (source["citation"], source["filename"], source["text"]),
            (1, "test.txt", PASSAGES[0]["text"]),
        )

        self.assertEqual(
            messages[-1].role.value,
            "user",
        )

    def test_passage_truncation(self):

        passage = {
            **PASSAGES[0],
            "text": "x" * 1500,
        }

        messages = build_llamaindex_messages(
            "Test question",
            [passage],
            [],
        )

        self.assertEqual(
            json.loads(messages[-1].content)["source_passages"][0]["text"],
            "x" * 1200,
        )

    def test_history_limit(self):

        history = [
            SimpleNamespace(
                role="user",
                content=f"Message {i}",
            )
            for i in range(6)
        ]

        messages = build_llamaindex_messages(
            "Latest question",
            PASSAGES,
            history,
        )

        self.assertEqual(len(messages), 6)

        self.assertEqual(
            messages[1].content,
            "Message 2",
        )

        self.assertEqual(
            json.loads(messages[-1].content)["question"],
            "Latest question",
        )

    def test_system_override(self):

        messages = build_llamaindex_messages(
            "Test question",
            PASSAGES,
            [],
            system_override="General assistant",
        )

        self.assertEqual(
            len(messages),
            2,
        )

        self.assertEqual(
            messages[0].content,
            "General assistant",
        )

    def test_memory_context(self):

        messages = build_llamaindex_messages(
            "Test question",
            PASSAGES,
            [],
            memory_context="\nMemory: test",
        )

        self.assertNotIn(
            "Memory: test",
            messages[0].content,
        )

        self.assertEqual(
            json.loads(messages[-1].content)["conversation_context"],
            "\nMemory: test",
        )

    @patch(
        "ai_frameworks.llamaindex_engine."
        "get_llamaindex_model"
    )
    def test_streaming_deltas(self, mocked_model):

        mocked_model.return_value.stream_chat.return_value = [
            SimpleNamespace(delta="Node"),
            SimpleNamespace(delta="WithScore"),
            SimpleNamespace(delta=None),
            SimpleNamespace(delta=" [1]"),
        ]

        fragments = list(
            stream_with_llamaindex(
                "Test question",
                PASSAGES,
                [],
                provider="ollama",
            )
        )

        self.assertEqual(
            fragments,
            ["Node", "WithScore", " [1]"],
        )

    @patch(
        "ai_frameworks.llamaindex_engine."
        "get_llamaindex_model"
    )
    def test_complete_generation(self, mocked_model):

        mocked_model.return_value.stream_chat.return_value = [
            SimpleNamespace(delta="Hello"),
            SimpleNamespace(delta=" world"),
        ]

        answer = generate_with_llamaindex(
            "Test question",
            PASSAGES,
            [],
            provider="ollama",
        )

        self.assertEqual(
            answer,
            "Hello world",
        )

    @patch(
        "ai_frameworks.llamaindex_engine."
        "get_llamaindex_model"
    )
    def test_empty_retrieval(self, mocked_model):

        answer = generate_with_llamaindex(
            "Test question",
            [],
            [],
            provider="ollama",
        )

        self.assertIn(
            "could not find enough information",
            answer,
        )

        mocked_model.assert_not_called()

    @patch(
        "ai_frameworks.llamaindex_engine."
        "get_llamaindex_model"
    )
    def test_empty_answer(self, mocked_model):

        mocked_model.return_value.stream_chat.return_value = [
            SimpleNamespace(delta=""),
            SimpleNamespace(delta=" "),
        ]

        with self.assertRaises(LlamaIndexEngineError):
            generate_with_llamaindex(
                "Test question",
                PASSAGES,
                [],
                provider="ollama",
            )

    @patch(
        "ai_frameworks.llamaindex_engine."
        "get_llamaindex_model"
    )
    def test_provider_failure(self, mocked_model):

        mocked_model.side_effect = RuntimeError(
            "Internal provider error"
        )

        with self.assertRaisesRegex(
            LlamaIndexEngineError,
            "LlamaIndex streaming failed",
        ):
            generate_with_llamaindex(
                "Test question",
                PASSAGES,
                [],
                provider="ollama",
            )

    def test_empty_question(self):

        with self.assertRaises(LlamaIndexEngineError):
            generate_with_llamaindex(
                "",
                PASSAGES,
                [],
                provider="ollama",
            )

    def test_unsupported_provider(self):

        with self.assertRaises(LlamaIndexEngineError):
            get_llamaindex_model(
                provider="openai"
            )
