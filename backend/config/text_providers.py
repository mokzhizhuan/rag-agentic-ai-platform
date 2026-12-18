"""Server-owned model endpoints and mounted text-provider credentials."""
from dataclasses import dataclass

from .secret_manager import _read_secret


@dataclass(frozen=True)
class HostedTextProvider:
    label: str
    endpoint: str
    secret: str
    model_env: str
    default_model: str
    token_field: str = 'max_tokens'


HOSTED_TEXT_PROVIDERS = {
    'gemini': HostedTextProvider(
        'Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions',
        'gemini_api_key', 'GEMINI_CHAT_MODEL', 'gemini-3.1-flash-lite',
    ),
    'groq': HostedTextProvider(
        'Groq', 'https://api.groq.com/openai/v1/chat/completions',
        'groq_api_key', 'GROQ_CHAT_MODEL', 'openai/gpt-oss-20b', 'max_completion_tokens',
    ),
    'openrouter': HostedTextProvider(
        'OpenRouter', 'https://openrouter.ai/api/v1/chat/completions',
        'openrouter_api_key', 'OPENROUTER_CHAT_MODEL', 'openrouter/free',
    ),
}
TEXT_PROVIDERS = ('ollama', 'openai', *HOSTED_TEXT_PROVIDERS)
EXTERNAL_TEXT_PROVIDERS = TEXT_PROVIDERS[1:]


def hosted_text_key(provider):
    return _read_secret(HOSTED_TEXT_PROVIDERS[provider].secret)
