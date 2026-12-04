import os
from dataclasses import dataclass
from uuid import UUID

from config.secret_manager import get_langflow_api_key

from .exceptions import (
    LangflowConfigurationError,
    LangflowDisabledError,
)


@dataclass(frozen=True)
class LangflowConfig:
    base_url: str
    flow_id: str
    timeout_seconds: int


def is_langflow_enabled() -> bool:
    return (
        os.getenv("LANGFLOW_ENABLED", "false")
        .strip()
        .lower()
        == "true"
    )


def get_langflow_config(
    *,
    rag: bool = False,
) -> LangflowConfig:

    if not is_langflow_enabled():
        raise LangflowDisabledError(
            "Langflow integration is disabled."
        )

    base_url = os.getenv(
        "LANGFLOW_BASE_URL",
        "http://langflow:7860",
    ).rstrip("/")

    # Only allow the approved internal Docker service.
    if base_url != "http://langflow:7860":
        raise LangflowConfigurationError(
            "Invalid Langflow server configuration."
        )

    flow_variable = (
        "LANGFLOW_RAG_FLOW_ID"
        if rag
        else "LANGFLOW_FLOW_ID"
    )

    flow_id = os.getenv(
        flow_variable, ""
    ).strip()

    try:
        flow_id = str(UUID(flow_id))
    except (ValueError, AttributeError):
        raise LangflowConfigurationError(
            "Invalid Langflow workflow configuration."
        ) from None
    if rag:
        try:
            basic_flow_id = str(UUID(
                os.getenv("LANGFLOW_FLOW_ID", "").strip()
            ))
        except (ValueError, AttributeError):
            raise LangflowConfigurationError(
                "Invalid basic workflow configuration."
            ) from None

        if flow_id == basic_flow_id:
            raise LangflowConfigurationError(
                "Basic and RAG workflows must be different."
            )
    try:
        timeout = int(
            os.getenv(
                "LANGFLOW_TIMEOUT_SECONDS",
                "300",
            )
        )
    except ValueError:
        raise LangflowConfigurationError(
            "Invalid Langflow timeout configuration."
        ) from None

    if not 1 <= timeout <= 600:
        raise LangflowConfigurationError(
            "Langflow timeout is outside the permitted range."
        )

    if not get_langflow_api_key():
        raise LangflowConfigurationError(
            "Langflow credentials are not configured."
        )

    return LangflowConfig(
        base_url=base_url,
        flow_id=flow_id,
        timeout_seconds=timeout,
    )