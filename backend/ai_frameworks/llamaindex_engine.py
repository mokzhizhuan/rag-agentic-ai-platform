
import os
import logging
from core.ai_resources import guarded_stream, keep_alive, read_timeout

from llama_index.llms.ollama import Ollama

from chat.providers import chat_settings

from .llamaindex_prompts import (
    build_llamaindex_messages,
)


logger = logging.getLogger(__name__)


class LlamaIndexEngineError(Exception):
    """LlamaIndex generation error."""
    pass


def get_llamaindex_model(provider=None):
    """Initialize the configured local LlamaIndex model."""

    selected_provider, model = chat_settings(
        provider
    )

    if selected_provider != "ollama":
        raise LlamaIndexEngineError(
            "LlamaIndex currently supports Ollama "
            "generation only."
        )

    return Ollama(
        model=model,
        base_url=os.getenv(
            "OLLAMA_BASE_URL",
            "http://host.docker.internal:11434",
        ).rstrip("/"),
        request_timeout=float(read_timeout(120)),
        temperature=0.2,
        context_window=4096,
        keep_alive=keep_alive(os.getenv("OLLAMA_KEEP_ALIVE", "5m")),
        additional_kwargs={
            "num_predict": int(
                os.getenv(
                    "OLLAMA_MAX_TOKENS",
                    "180",
                )
            ),
        },
    )


def stream_with_llamaindex(
    question,
    passages,
    history,
    provider=None,
    system_override=None,
    memory_context="",
):
    """Yield incremental text from LlamaIndex."""

    try:
        if (
            not isinstance(question, str)
            or not question.strip()
        ):
            raise LlamaIndexEngineError(
                "Question cannot be empty."
            )

        if not passages and system_override is None:
            yield (
                "I could not find enough information "
                "in your uploaded documents to answer that."
            )
            return

        llm = get_llamaindex_model(provider)

        messages = build_llamaindex_messages(
            question=question,
            passages=passages,
            history=history,
            system_override=system_override,
            memory_context=memory_context,
        )

        has_text = False

        for chunk in guarded_stream(lambda: llm.stream_chat(messages)):

            delta = chunk.delta or ""

            if delta:
                if delta.strip():
                    has_text = True

                yield delta

        if not has_text:
            raise LlamaIndexEngineError(
                "LlamaIndex returned an empty answer."
            )

    except LlamaIndexEngineError:
        raise

    except Exception as exc:

        logger.warning(
            "LlamaIndex streaming failed: %s",
            type(exc).__name__,
        )

        raise LlamaIndexEngineError(
            "LlamaIndex streaming failed."
        ) from None


def generate_with_llamaindex(
    question,
    passages,
    history,
    provider=None,
    system_override=None,
    memory_context="",
):
    """Collect the streaming output into a complete answer."""

    return "".join(
        stream_with_llamaindex(
            question=question,
            passages=passages,
            history=history,
            provider=provider,
            system_override=system_override,
            memory_context=memory_context,
        )
    ).strip()
