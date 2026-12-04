
import logging
import time
from uuid import uuid4

import requests

from config.secret_manager import get_langflow_api_key

from .context import MAX_REQUEST_CHARS
from .config import get_langflow_config

from .exceptions import (
    LangflowAuthenticationError,
    LangflowConfigurationError,
    LangflowConnectionError,
    LangflowTimeoutError,
    LangflowResponseError,
)


logger = logging.getLogger(__name__)


def extract_answer(data) -> str:
    """Extract the generated answer from Langflow."""

    try:
        answer = (
            data["outputs"][0]
            ["outputs"][0]
            ["results"]["message"]["text"]
        )

    except (KeyError, IndexError, TypeError):
        raise LangflowResponseError(
            "Unexpected Langflow response structure."
        ) from None

    if not isinstance(answer, str):
        raise LangflowResponseError(
            "Invalid Langflow answer."
        )

    answer = answer.strip()

    if not answer:
        raise LangflowResponseError(
            "Langflow returned an empty answer."
        )

    return answer


def run_langflow(question: str) -> dict:
    """Execute the existing basic-chat workflow."""

    if not isinstance(question, str):
        raise ValueError(
            "Question must be text."
        )

    question = question.strip()

    if not 2 <= len(question) <= 1000:
        raise ValueError(
            "Question must contain 2-1000 characters."
        )

    return _execute_langflow(
        question,
        rag=False,
    )


def run_langflow_rag(request_text: str) -> dict:
    """Execute the owner-isolated RAG generation workflow."""

    if not isinstance(request_text, str):
        raise ValueError(
            "RAG request must be text."
        )

    request_text = request_text.strip()

    if not 2 <= len(request_text) <= MAX_REQUEST_CHARS:
        raise ValueError(
            "Invalid RAG request length."
        )

    return _execute_langflow(
        request_text,
        rag=True,
    )


def _execute_langflow(
    input_value: str,
    *,
    rag: bool,
) -> dict:
    """Shared secure HTTP execution for both workflows."""

    # Select the backend-configured workflow.
    config = (
        get_langflow_config(rag=True)
        if rag
        else get_langflow_config()
    )

    api_key = get_langflow_api_key()

    if not api_key:
        raise LangflowConfigurationError(
            "Langflow credentials are not configured."
        )

    url = (
        f"{config.base_url}"
        f"/api/v1/run/{config.flow_id}"
    )

    # Generate a separate session for every execution.
    payload = {
        "input_value": input_value,
        "input_type": "chat",
        "output_type": "chat",
        "session_id": str(uuid4()),
    }

    started = time.perf_counter()

    try:
        response = requests.post(
            url,
            params={"stream": "false"},
            headers={
                "x-api-key": api_key,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=(10, config.timeout_seconds),
            allow_redirects=False,
        )

    except requests.Timeout:
        logger.warning(
            "Langflow execution timed out."
        )

        raise LangflowTimeoutError(
            "Langflow execution timed out."
        ) from None

    except requests.RequestException:
        logger.warning(
            "Langflow connection failed."
        )

        raise LangflowConnectionError(
            "Unable to connect to Langflow."
        ) from None

    if response.status_code in (401, 403):
        raise LangflowAuthenticationError(
            "Langflow authentication failed."
        )

    if response.status_code != 200:

        logger.warning(
            "Langflow returned HTTP %s",
            response.status_code,
        )

        raise LangflowResponseError(
            "Langflow execution failed."
        )

    try:
        data = response.json()

    except ValueError:
        raise LangflowResponseError(
            "Langflow returned invalid JSON."
        ) from None

    answer = extract_answer(data)

    elapsed_ms = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    return {
        "engine": "langflow",
        "answer": answer,
        "latency_ms": elapsed_ms,
    }
