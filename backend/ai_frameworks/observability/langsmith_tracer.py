
from datetime import datetime, timezone
from uuid import uuid4

from langsmith import Client

from config.secret_manager import get_langsmith_api_key

from .config import (
    LANGSMITH_ENDPOINT,
    LANGSMITH_PROJECT,
    is_tracing_enabled,
)

from .privacy import sanitize_metadata


def submit_trace(
    metadata: dict,
    started_at: datetime,
    ended_at: datetime,
):

    if not is_tracing_enabled():
        return None

    api_key = get_langsmith_api_key()

    if not api_key:
        raise RuntimeError(
            "LangSmith API key is not configured."
        )

    safe_metadata = sanitize_metadata(metadata)

    run_id = uuid4()

    try:
        client = Client(
            api_key=api_key,
            api_url=LANGSMITH_ENDPOINT,
            auto_batch_tracing=False,
            hide_inputs=True,
            hide_outputs=True,
        )

        try:

            client.create_run(
                id=run_id,
                name="rag-platform-execution",
                run_type="chain",
                project_name=LANGSMITH_PROJECT,
                inputs={},
                outputs={},
                start_time=started_at,
                end_time=ended_at,
                extra={
                    "metadata": safe_metadata
                },
                error=(
                    "Execution failed"
                    if safe_metadata.get("status") == "error"
                    else None
                ),
                tags=[
                    "rag-platform",
                    "metadata-only",
                ],
            )

            return str(run_id)

        finally:
            client.close()
    except Exception:
        raise RuntimeError("LangSmith export failed.") from None
