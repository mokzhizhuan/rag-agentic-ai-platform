"""Haystack chat generation for local Ollama and every configured hosted provider."""
import logging
import os
import queue
import threading

# Haystack reports usage to a third party unless this is set before its first import.
os.environ["HAYSTACK_TELEMETRY_ENABLED"] = "False"

from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.dataclasses import ChatMessage
from haystack.utils import Secret
from haystack_integrations.components.generators.ollama import OllamaChatGenerator

from chat.providers import build_messages, chat_settings
from config.secret_manager import get_openai_api_key
from config.text_providers import HOSTED_TEXT_PROVIDERS, hosted_text_key
from core.ai_resources import guarded_stream, keep_alive, read_timeout

logger = logging.getLogger(__name__)
ROLES = {"system": ChatMessage.from_system, "user": ChatMessage.from_user, "assistant": ChatMessage.from_assistant}


class HaystackEngineError(Exception):
    """Haystack generation error that is safe to show."""


class _Stopped(Exception):
    """The reader closed the stream, for example when the user pressed Stop."""


def get_haystack_model(provider=None):
    """Return (provider, generator) using the same models, limits and mounted keys as custom chat."""
    provider, model = chat_settings(provider)
    if provider == "ollama":
        return provider, OllamaChatGenerator(
            model=model, url=os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434").rstrip("/"),
            timeout=float(read_timeout(120)), keep_alive=keep_alive(os.getenv("OLLAMA_KEEP_ALIVE", "5m")),
            generation_kwargs={"temperature": 0.2, "num_ctx": 4096,
                               "num_predict": int(os.getenv("OLLAMA_MAX_TOKENS", "180"))})
    hosted = HOSTED_TEXT_PROVIDERS.get(provider)
    key = hosted_text_key(provider) if hosted else get_openai_api_key()
    if not key:
        raise HaystackEngineError(f"{hosted.label if hosted else 'OpenAI'} is not configured on the backend")
    if hosted:
        options = {hosted.token_field: hosted.output_tokens}
        if not hosted.always_thinks:
            options["temperature"] = 0.2
    else:
        options = {"max_completion_tokens": int(os.getenv("OPENAI_MAX_TOKENS", "800"))}
        if not model.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4")):
            options["temperature"] = 0.2
    return provider, OpenAIChatGenerator(
        api_key=Secret.from_token(key), model=model, timeout=120, max_retries=0, generation_kwargs=options,
        api_base_url=hosted.base_url if hosted else "https://api.openai.com/v1",
        http_client_kwargs={"follow_redirects": False})


def _stream(generator, messages):
    """Turn Haystack's callback into an iterator; closing it stops the provider request."""
    chunks, stopped = queue.Queue(maxsize=64), threading.Event()

    def put(item):
        while not stopped.is_set():
            try:
                return chunks.put(item, timeout=.2)
            except queue.Full:
                continue
        raise _Stopped

    def work():
        try:
            generator.run(messages, streaming_callback=lambda chunk: put(chunk.content or ""))
            put(None)
        except _Stopped:
            pass
        except Exception as exc:
            try:
                put(exc)
            except _Stopped:
                pass

    threading.Thread(target=work, daemon=True, name="haystack-stream").start()
    try:
        while (item := chunks.get()) is not None:
            if isinstance(item, Exception):
                raise item
            if item:
                yield item
    finally:
        stopped.set()


def stream_with_haystack(question, passages, history, provider=None, system_override=None, memory_context=""):
    """Yield answer text using the shared grounded prompt."""
    if not isinstance(question, str) or not question.strip():
        raise HaystackEngineError("Question cannot be empty.")
    if not passages and system_override is None:
        yield "I could not find enough information in your uploaded documents to answer that."
        return
    try:
        provider, generator = get_haystack_model(provider)
        messages = [ROLES[m["role"]](m["content"]) for m in build_messages(
            question, passages, history, system_override=system_override, memory_context=memory_context)]
        found = False
        for text in guarded_stream(lambda: _stream(generator, messages), provider):
            found = found or bool(text.strip())
            yield text
        if not found:
            raise HaystackEngineError("Haystack returned an empty answer.")
    except HaystackEngineError:
        raise
    except Exception as exc:
        # Provider errors can contain request details, so only the type is logged.
        logger.warning("Haystack streaming failed: %s", type(exc).__name__)
        raise HaystackEngineError("Haystack could not reach the selected provider. Check its key, limits and model.") from None
