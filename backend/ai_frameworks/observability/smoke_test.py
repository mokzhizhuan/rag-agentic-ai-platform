
from datetime import datetime, timezone
from time import perf_counter

from .privacy import sanitize_metadata
from .langsmith_tracer import submit_trace


def run_privacy_test():

    metadata = {
        "engine": "langgraph",
        "provider": "synthetic",
        "route": "calculator",
        "status": "success",
        "duration_ms": 10.5,
        "graph_nodes": 4,
        "question": "PRIVATE_TEST_QUESTION",
        "answer": "PRIVATE_TEST_ANSWER",
        "document": "PRIVATE_DOCUMENT",
        "api_key": "FAKE_SECRET_KEY",
        "owner_sub": "PRIVATE_USER_ID",
    }

    safe = sanitize_metadata(metadata)

    assert "question" not in safe
    assert "answer" not in safe
    assert "document" not in safe
    assert "api_key" not in safe
    assert "owner_sub" not in safe

    assert safe["engine"] == "langgraph"
    assert safe["graph_nodes"] == 4

    print("Sanitized metadata:", safe)
    print("Privacy test: PASS")


def run_smoke_test():

    started_at = datetime.now(timezone.utc)

    start = perf_counter()

    result = 25 * 12

    duration_ms = (
        perf_counter() - start
    ) * 1000

    ended_at = datetime.now(timezone.utc)

    metadata = {
        "engine": "custom",
        "provider": "synthetic",
        "route": "calculator",
        "status": "success",
        "duration_ms": duration_ms,
    }

    run_id = submit_trace(
        metadata=metadata,
        started_at=started_at,
        ended_at=ended_at,
    )

    print("Calculator result:", result)

    if run_id is None:
        print("Tracing disabled. No trace submitted.")
        return

    print("LangSmith trace ID:", run_id)
    print("Trace submission completed.")
