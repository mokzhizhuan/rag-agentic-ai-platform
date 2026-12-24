"""Server-owned model endpoints and mounted text-provider credentials."""
from dataclasses import dataclass

from .secret_manager import _read_secret, is_openai_configured


@dataclass(frozen=True)
class HostedTextProvider:
    label: str
    endpoint: str
    secret: str
    model_env: str
    default_model: str
    token_field: str = 'max_tokens'
    # Reasoning models spend part of this budget before the visible answer.
    output_tokens: int = 1024
    access: str = 'free_tier'  # free_tier, trial or paid
    key_url: str = ''
    # Claude rejects a custom temperature, and its thinking counts towards the token limit.
    always_thinks: bool = False

    @property
    def base_url(self):
        return self.endpoint.removesuffix('/chat/completions')


HOSTED_TEXT_PROVIDERS = {
    'gemini': HostedTextProvider(
        'Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions',
        'gemini_api_key', 'GEMINI_CHAT_MODEL', 'gemini-3.1-flash-lite',
        key_url='https://aistudio.google.com/apikey',
    ),
    'groq': HostedTextProvider(
        'Groq', 'https://api.groq.com/openai/v1/chat/completions',
        'groq_api_key', 'GROQ_CHAT_MODEL', 'openai/gpt-oss-20b', 'max_completion_tokens',
        key_url='https://console.groq.com/keys',
    ),
    'openrouter': HostedTextProvider(
        'OpenRouter', 'https://openrouter.ai/api/v1/chat/completions',
        'openrouter_api_key', 'OPENROUTER_CHAT_MODEL', 'openrouter/free',
        key_url='https://openrouter.ai/keys',
    ),
    # Free access checked in December 2026. Limits change, so docs link to each provider.
    'mistral': HostedTextProvider(
        'Mistral', 'https://api.mistral.ai/v1/chat/completions',
        'mistral_api_key', 'MISTRAL_CHAT_MODEL', 'mistral-small-latest',
        key_url='https://console.mistral.ai/api-keys',
    ),
    'cohere': HostedTextProvider(
        'Cohere', 'https://api.cohere.ai/compatibility/v1/chat/completions',
        'cohere_api_key', 'COHERE_CHAT_MODEL', 'command-a-plus-05-2026',
        access='trial', key_url='https://dashboard.cohere.com/api-keys',
    ),
    'nvidia': HostedTextProvider(
        'NVIDIA', 'https://integrate.api.nvidia.com/v1/chat/completions',
        'nvidia_api_key', 'NVIDIA_CHAT_MODEL', 'nvidia/nemotron-3-super-120b-a12b',
        output_tokens=2048, access='trial', key_url='https://build.nvidia.com',
    ),
    'sambanova': HostedTextProvider(
        'SambaNova', 'https://api.sambanova.ai/v1/chat/completions',
        'sambanova_api_key', 'SAMBANOVA_CHAT_MODEL', 'gpt-oss-120b',
        output_tokens=2048, access='trial', key_url='https://cloud.sambanova.ai/apis',
    ),
    # shortcut: Anthropic's OpenAI-compatible endpoint, meant mainly for testing; move to its native API for heavy use.
    'claude': HostedTextProvider(
        'Claude', 'https://api.anthropic.com/v1/chat/completions',
        'claude_api_key', 'CLAUDE_CHAT_MODEL', 'claude-haiku-5-5',
        output_tokens=2048, access='paid', key_url='https://platform.claude.com/settings/keys',
        always_thinks=True,
    ),
}
TEXT_PROVIDERS = ('ollama', 'openai', *HOSTED_TEXT_PROVIDERS)
EXTERNAL_TEXT_PROVIDERS = TEXT_PROVIDERS[1:]


def hosted_text_key(provider):
    return _read_secret(HOSTED_TEXT_PROVIDERS[provider].secret)


def text_provider_catalog():
    """Which providers are ready to use. Reports only whether a key is mounted, never the key."""
    from chat.providers import chat_settings
    rows = [dict(id='ollama', label='Ollama', access='local', configured=True, key_url='', secret=''),
            dict(id='openai', label='OpenAI', access='paid', configured=is_openai_configured(),
                 key_url='https://platform.openai.com/api-keys', secret='openai_api_key')]
    rows += [dict(id=name, label=p.label, access=p.access, configured=bool(hosted_text_key(name)),
                  key_url=p.key_url, secret=p.secret) for name, p in HOSTED_TEXT_PROVIDERS.items()]
    return [dict(row, model=chat_settings(row['id'])[1], external=row['id'] in EXTERNAL_TEXT_PROVIDERS) for row in rows]
