
from time import perf_counter

from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider

from config.secret_manager import (
    get_langfuse_public_key,
    get_langfuse_secret_key,
)

from .langfuse_config import (
    LANGFUSE_BASE_URL,
    is_langfuse_enabled,
)

from .privacy import sanitize_metadata


def run_smoke_test():

    if not is_langfuse_enabled():
        print("Langfuse disabled. No trace submitted.")
        return

    public_key = get_langfuse_public_key()
    secret_key = get_langfuse_secret_key()

    if not public_key or not secret_key:
        raise RuntimeError(
            "Langfuse credentials are not configured."
        )

    # Isolated OpenTelemetry provider.
    tracer_provider = TracerProvider()

    client = Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=LANGFUSE_BASE_URL,
        tracer_provider=tracer_provider,
    )

    try:
        if not client.auth_check():
            raise RuntimeError(
                "Langfuse authentication failed."
            )

        print("Langfuse authentication: PASS")

        with client.start_as_current_observation(
            name="rag-platform-synthetic-test",
            as_type="span",
        ) as span:

            start = perf_counter()

            result = 25 * 12

            duration_ms = (
                perf_counter() - start
            ) * 1000

            metadata = sanitize_metadata({
                "engine": "custom",
                "provider": "synthetic",
                "route": "calculator",
                "status": "success",
                "duration_ms": duration_ms,
            })

            span.update(metadata=metadata)

            trace_id = client.get_current_trace_id()

        client.flush()

        print("Calculator result:", result)
        print("Langfuse trace ID:", trace_id)
        print("Flush completed. Verify in dashboard.")

    finally:
        client.shutdown()
