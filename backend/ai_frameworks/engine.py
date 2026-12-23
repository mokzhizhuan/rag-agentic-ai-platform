
from chat.providers import (
    stream_generate as custom_stream_generate,
    ChatProviderError,
)

from .langchain_engine import LangChainEngineError
from .langchain_chains import stream_with_chain

from .llamaindex_engine import (
    LlamaIndexEngineError,
    stream_with_llamaindex,
)


SUPPORTED_ENGINES = (
    "custom",
    "langchain",
    "langgraph",
    "llamaindex",
    "haystack",
)


def stream_with_engine(
    question,
    passages,
    history,
    provider_override=None,
    system_override=None,
    memory_context="",
    engine="custom",
):
    """Dispatch generation to the selected AI framework."""

    if engine not in SUPPORTED_ENGINES:
        raise ChatProviderError(
            "Unsupported AI framework."
        )

    # Custom Python pipeline.
    if engine == "custom":

        yield from custom_stream_generate(
            question,
            passages,
            history,
            provider_override=provider_override,
            system_override=system_override,
            memory_context=memory_context,
        )

        return

    # LangGraph has its own execution pipeline.
    if engine == "langgraph":
        raise ChatProviderError(
            "LangGraph must use the graph execution pipeline."
        )

    # LlamaIndex generation pipeline.
    if engine == "llamaindex":

        try:
            yield from stream_with_llamaindex(
                question=question,
                passages=passages,
                history=history,
                provider=provider_override,
                system_override=system_override,
                memory_context=memory_context,
            )

        except LlamaIndexEngineError as exc:
            raise ChatProviderError(
                str(exc)
            ) from None

        return

    # Haystack generation pipeline.
    if engine == "haystack":
        from .haystack_engine import HaystackEngineError, stream_with_haystack
        try:
            yield from stream_with_haystack(
                question=question,
                passages=passages,
                history=history,
                provider=provider_override,
                system_override=system_override,
                memory_context=memory_context,
            )
        except HaystackEngineError as exc:
            raise ChatProviderError(str(exc)) from None
        return

    # LangChain LCEL pipeline.
    try:

        yield from stream_with_chain(
            question=question,
            passages=passages,
            history=history,
            provider=provider_override,
            system_override=system_override,
            memory_context=memory_context,
        )

    except LangChainEngineError as exc:

        raise ChatProviderError(
            str(exc)
        ) from None
