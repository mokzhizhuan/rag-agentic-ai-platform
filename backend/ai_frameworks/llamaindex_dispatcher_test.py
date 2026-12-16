
import unittest

from unittest.mock import patch

from chat.providers import ChatProviderError

from ai_frameworks.engine import (
    SUPPORTED_ENGINES,
    stream_with_engine,
)

from ai_frameworks.llamaindex_engine import (
    LlamaIndexEngineError,
)


class LlamaIndexDispatcherTests(unittest.TestCase):

    def test_framework_registered(self):
        self.assertIn(
            "llamaindex",
            SUPPORTED_ENGINES,
        )

    @patch(
        "ai_frameworks.engine.stream_with_llamaindex"
    )
    def test_llamaindex_dispatch(self, mocked_stream):

        mocked_stream.return_value = iter([
            "Hello",
            " world",
        ])

        answer = "".join(
            stream_with_engine(
                "Test question",
                [],
                [],
                provider_override="ollama",
                engine="llamaindex",
            )
        )

        self.assertEqual(
            answer,
            "Hello world",
        )

        mocked_stream.assert_called_once_with(
            question="Test question",
            passages=[],
            history=[],
            provider="ollama",
            system_override=None,
            memory_context="",
        )

    @patch(
        "ai_frameworks.engine.stream_with_llamaindex"
    )
    def test_override_and_memory(self, mocked_stream):

        mocked_stream.return_value = iter(["Answer"])

        list(
            stream_with_engine(
                "Test question",
                [],
                [],
                provider_override="ollama",
                system_override="General assistant",
                memory_context="Test memory",
                engine="llamaindex",
            )
        )

        mocked_stream.assert_called_once_with(
            question="Test question",
            passages=[],
            history=[],
            provider="ollama",
            system_override="General assistant",
            memory_context="Test memory",
        )

    @patch(
        "ai_frameworks.engine.stream_with_llamaindex"
    )
    def test_controlled_error(self, mocked_stream):

        mocked_stream.side_effect = (
            LlamaIndexEngineError(
                "LlamaIndex streaming failed."
            )
        )

        with self.assertRaisesRegex(
            ChatProviderError,
            "LlamaIndex streaming failed",
        ):
            list(
                stream_with_engine(
                    "Test question",
                    [],
                    [],
                    engine="llamaindex",
                )
            )

    @patch("ai_frameworks.engine.stream_with_chain")
    @patch(
        "ai_frameworks.engine.stream_with_llamaindex"
    )
    def test_no_langchain_fallthrough(
        self,
        mocked_llamaindex,
        mocked_langchain,
    ):

        mocked_llamaindex.return_value = iter([
            "Answer"
        ])

        list(
            stream_with_engine(
                "Test question",
                [],
                [],
                engine="llamaindex",
            )
        )

        mocked_langchain.assert_not_called()

    @patch(
        "ai_frameworks.engine.custom_stream_generate"
    )
    def test_custom_dispatch_preserved(self, mocked_stream):

        mocked_stream.return_value = iter([
            "Custom answer"
        ])

        answer = "".join(
            stream_with_engine(
                "Test question",
                [],
                [],
                engine="custom",
            )
        )

        self.assertEqual(
            answer,
            "Custom answer",
        )

    @patch("ai_frameworks.engine.stream_with_chain")
    def test_langchain_dispatch_preserved(self, mocked_stream):

        mocked_stream.return_value = iter([
            "LangChain answer"
        ])

        answer = "".join(
            stream_with_engine(
                "Test question",
                [],
                [],
                engine="langchain",
            )
        )

        self.assertEqual(
            answer,
            "LangChain answer",
        )

    def test_langgraph_requires_graph_pipeline(self):

        with self.assertRaises(ChatProviderError):
            list(
                stream_with_engine(
                    "Test question",
                    [],
                    [],
                    engine="langgraph",
                )
            )

    def test_unsupported_framework(self):

        with self.assertRaises(ChatProviderError):
            list(
                stream_with_engine(
                    "Test question",
                    [],
                    [],
                    engine="unknown-framework",
                )
            )
