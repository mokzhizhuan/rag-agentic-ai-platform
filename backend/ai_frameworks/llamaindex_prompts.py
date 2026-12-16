
from llama_index.core.llms import (
    ChatMessage,
    MessageRole,
)

from chat.providers import build_messages


def build_llamaindex_messages(
    question,
    passages,
    history,
    system_override=None,
    memory_context="",
):
    """Convert shared RAG prompts into LlamaIndex messages."""

    messages = build_messages(
        question, passages, history,
        system_override=system_override, memory_context=memory_context,
    )

    roles = {
        "system": MessageRole.SYSTEM,
        "user": MessageRole.USER,
        "assistant": MessageRole.ASSISTANT,
    }

    result = []

    for message in messages:

        role = message["role"]

        if role not in roles:
            raise ValueError(
                "Unsupported message role."
            )

        result.append(
            ChatMessage(
                role=roles[role],
                content=message["content"],
            )
        )

    return result
