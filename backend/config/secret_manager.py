
import os
from pathlib import Path


def get_openai_api_key() -> str:
    secret_path = Path(
        "/run/secrets/openai_api_key"
    )

    if secret_path.is_file():
        return secret_path.read_text(
            encoding="utf-8-sig"
        ).strip()

    return ""


def is_openai_configured() -> bool:
    return bool(get_openai_api_key())


def get_langsmith_api_key() -> str:
    secret_path = Path("/run/secrets/langsmith_api_key")
    if secret_path.is_file():
        return secret_path.read_text(encoding="utf-8-sig").strip()
    return ""


def is_langsmith_configured() -> bool:
    return bool(get_langsmith_api_key())


def get_langfuse_public_key() -> str:
    secret_path = Path("/run/secrets/langfuse_public_key")
    if secret_path.is_file():
        return secret_path.read_text(encoding="utf-8-sig").strip()
    return ""


def get_langfuse_secret_key() -> str:
    secret_path = Path("/run/secrets/langfuse_secret_key")
    if secret_path.is_file():
        return secret_path.read_text(encoding="utf-8-sig").strip()
    return ""


def is_langfuse_configured() -> bool:
    return bool(get_langfuse_public_key() and get_langfuse_secret_key())

# Phase 10.9 - Langflow secret management

def get_langflow_api_key() -> str:
    secret_path = Path("/run/secrets/langflow_api_key")

    if secret_path.is_file():
        return secret_path.read_text(
            encoding="utf-8-sig"
        ).strip()

    return ""


def is_langflow_configured() -> bool:
    return bool(get_langflow_api_key())