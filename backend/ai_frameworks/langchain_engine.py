
import os
import logging
from core.ai_resources import local_call, guarded_stream, keep_alive, read_timeout

from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    AIMessage,
)

from config.secret_manager import get_openai_api_key


logger = logging.getLogger(__name__)


class LangChainEngineError(Exception):
    pass


def get_langchain_model(provider=None):
    """Create a LangChain chat model."""

    provider = (
        provider or os.getenv("AI_PROVIDER", "ollama")
    ).strip().lower()

    if provider == "ollama":

        return ChatOllama(
            model=os.getenv(
                "OLLAMA_CHAT_MODEL",
                "llama3.2"
            ),
            base_url=os.getenv(
                "OLLAMA_BASE_URL",
                "http://host.docker.internal:11434"
            ),
            temperature=0.2,
            num_ctx=4096,
            num_predict=int(
                os.getenv("OLLAMA_MAX_TOKENS", "180")
            ),
            keep_alive=keep_alive(os.getenv("OLLAMA_KEEP_ALIVE", "5m")),
            client_kwargs={"timeout": read_timeout(120)},
        )

    if provider == "openai":

        key = get_openai_api_key()

        if not key:
            raise LangChainEngineError(
                "OpenAI secret is not configured."
            )

        model = os.getenv(
            "OPENAI_CHAT_MODEL",
            "gpt-4.1-mini"
        )

        options = {
            "model": model,
            "api_key": key,
            "base_url": "https://api.openai.com/v1",
            "timeout": 120,
            "max_retries": 0,
            "max_tokens": int(
                os.getenv("OPENAI_MAX_TOKENS", "800")
            ),
        }

        if not model.startswith(
            ("gpt-5", "gpt-6", "o1", "o3", "o4")
        ):
            options["temperature"] = 0.2

        return ChatOpenAI(**options)

    raise LangChainEngineError(
        "Unsupported AI provider."
    )


def convert_messages(messages):
    """Convert existing message dictionaries."""

    result = []

    for message in messages:

        role = message.get("role")
        content = message.get("content", "")

        if role == "system":
            result.append(
                SystemMessage(content=content)
            )

        elif role == "user":
            result.append(
                HumanMessage(content=content)
            )

        elif role == "assistant":
            result.append(
                AIMessage(content=content)
            )

        else:
            raise LangChainEngineError(
                "Unsupported message role."
            )

    return result


def extract_text(content):
    """Extract text from model output."""

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        return "".join(
            block if isinstance(block, str)
            else block.get("text", "")
            for block in content
            if isinstance(block, str)
            or (
                isinstance(block, dict)
                and block.get("type") == "text"
            )
        )

    return ""


def generate(messages, provider=None):
    """Generate a complete response."""

    try:

        llm = get_langchain_model(provider)

        with local_call((provider or os.getenv("AI_PROVIDER", "ollama")).strip().lower()):
            response = llm.invoke(convert_messages(messages))

        return extract_text(response.content)

    except LangChainEngineError:
        raise

    except Exception as exc:

        logger.warning(
            "LangChain generation failed: %s",
            type(exc).__name__
        )

        raise LangChainEngineError(
            "LangChain generation failed."
        ) from None


def stream_generate(messages, provider=None):
    """Generate a streaming response."""

    try:

        llm = get_langchain_model(provider)

        for chunk in guarded_stream(lambda: llm.stream(convert_messages(messages)),
                                    (provider or os.getenv("AI_PROVIDER", "ollama")).strip().lower()):

            text = extract_text(chunk.content)

            if text:
                yield text

    except LangChainEngineError:
        raise

    except Exception as exc:

        logger.warning(
            "LangChain streaming failed: %s",
            type(exc).__name__
        )

        raise LangChainEngineError(
            "LangChain streaming failed."
        ) from None
