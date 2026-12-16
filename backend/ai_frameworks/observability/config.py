
import os

from config.secret_manager import get_langsmith_api_key


LANGSMITH_PROJECT = "rag-agentic-ai-platform-dev"

LANGSMITH_ENDPOINT = "https://api.smith.langchain.com"


def is_tracing_enabled() -> bool:
    return os.getenv(
        "RAG_LANGSMITH_ENABLED", "false"
    ).strip().lower() == "true"


def get_tracing_config() -> dict:
    return {
        "enabled": is_tracing_enabled(),
        "configured": bool(get_langsmith_api_key()),
        "project": LANGSMITH_PROJECT,
        "privacy_mode": "metadata_only",
        "automatic_tracing": False,
    }
