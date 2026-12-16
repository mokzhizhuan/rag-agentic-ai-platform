
import logging
import os
from core.ai_resources import local_call, guarded_stream

from langchain_core.output_parsers import StrOutputParser

from .langchain_engine import (
    get_langchain_model,
    LangChainEngineError,
)

from .langchain_prompts import build_prompt_inputs


logger = logging.getLogger(__name__)


def create_generation_chain(
    prompt,
    provider=None,
):
    """Compose the LangChain generation pipeline."""

    model = get_langchain_model(provider)

    chain = (
        prompt
        | model
        | StrOutputParser()
    )

    return chain


def generate_with_chain(
    question,
    passages,
    history,
    provider=None,
    system_override=None,
    memory_context="",
):
    """Generate a complete response using LCEL."""

    try:

        prompt, inputs = build_prompt_inputs(
            question=question,
            passages=passages,
            history=history,
            system_override=system_override,
            memory_context=memory_context,
        )

        chain = create_generation_chain(
            prompt,
            provider,
        )

        with local_call((provider or os.getenv("AI_PROVIDER", "ollama")).strip().lower()):
            return chain.invoke(inputs)

    except LangChainEngineError:
        raise

    except Exception as exc:

        logger.warning(
            "LCEL generation failed: %s",
            type(exc).__name__,
        )

        raise LangChainEngineError(
            "LCEL generation failed."
        ) from None


def stream_with_chain(
    question,
    passages,
    history,
    provider=None,
    system_override=None,
    memory_context="",
):
    """Stream generated text through an LCEL chain."""

    try:

        prompt, inputs = build_prompt_inputs(
            question=question,
            passages=passages,
            history=history,
            system_override=system_override,
            memory_context=memory_context,
        )

        chain = create_generation_chain(
            prompt,
            provider,
        )

        for chunk in guarded_stream(lambda: chain.stream(inputs),
                                    (provider or os.getenv("AI_PROVIDER", "ollama")).strip().lower()):

            if chunk:
                yield chunk

    except LangChainEngineError:
        raise

    except Exception as exc:

        logger.warning(
            "LCEL streaming failed: %s",
            type(exc).__name__,
        )

        raise LangChainEngineError(
            "LCEL streaming failed."
        ) from None
