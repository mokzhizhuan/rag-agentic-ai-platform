
from chat.providers import (
    build_messages,
    stream_generate as custom_stream_generate,
    ChatProviderError,
)

from .langchain_engine import (
    stream_generate as langchain_stream_generate,
    LangChainEngineError,
)


SUPPORTED_ENGINES = (
    "custom",
    "langchain",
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

    messages = build_messages(
        question,
        passages,
        history,
    )

    if system_override is not None:
        messages = [
            {
                "role": "system",
                "content": system_override,
            },
            {
                "role": "user",
                "content": question,
            },
        ]

    if memory_context:
        if messages and messages[0]["role"] == "system":
            messages[0]["content"] += memory_context

    try:
        yield from langchain_stream_generate(
            messages,
            provider=provider_override,
        )

    except LangChainEngineError as exc:
        raise ChatProviderError(str(exc)) from None
