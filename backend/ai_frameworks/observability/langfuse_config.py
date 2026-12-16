
import os

from config.secret_manager import is_langfuse_configured


LANGFUSE_BASE_URL = "https://cloud.langfuse.com"


def is_langfuse_enabled() -> bool:
    return os.getenv(
        "RAG_LANGFUSE_ENABLED", "false"
    ).strip().lower() == "true"


def get_langfuse_config() -> dict:
    return {
        "enabled": is_langfuse_enabled(),
        "configured": is_langfuse_configured(),
        "base_url": LANGFUSE_BASE_URL,
        "privacy_mode": "metadata_only",
        "automatic_tracing": False,
    }
