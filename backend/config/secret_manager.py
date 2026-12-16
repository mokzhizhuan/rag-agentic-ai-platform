"""Read mounted credentials without logging or exposing file errors."""
from pathlib import Path


def _read_secret(name):
    try:
        with (Path('/run/secrets') / name).open('rb') as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            return ''
        value = raw.decode('utf-8-sig').strip()
        if any(ord(c) < 33 or ord(c) == 127 for c in value):
            return ''
        return value
    except (OSError, UnicodeError):
        return ''


def get_openai_api_key() -> str:
    return _read_secret('openai_api_key')


def get_langsmith_api_key() -> str:
    return _read_secret('langsmith_api_key')


def get_langfuse_public_key() -> str:
    return _read_secret('langfuse_public_key')


def get_langfuse_secret_key() -> str:
    return _read_secret('langfuse_secret_key')


def get_langflow_api_key() -> str:
    return _read_secret('langflow_api_key')


def is_openai_configured() -> bool:
    return bool(get_openai_api_key())


def is_langsmith_configured() -> bool:
    return bool(get_langsmith_api_key())


def is_langfuse_configured() -> bool:
    return bool(get_langfuse_public_key() and get_langfuse_secret_key())


def is_langflow_configured() -> bool:
    return bool(get_langflow_api_key())
