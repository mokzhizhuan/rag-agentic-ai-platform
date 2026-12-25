"""Observe SSE outcomes without claiming provider cancellation."""
import json
from time import perf_counter


def _reason(event):
    try:
        code = json.loads(event.split("data: ", 1)[1]).get("code")
        return code if isinstance(code, str) else None
    except (IndexError, ValueError, AttributeError):
        return None


def observe_stream(events, telemetry, on_finish):
    status = "error"
    terminal = False
    iterator = iter(events)
    started = perf_counter()
    try:
        for event in iterator:
            if event.startswith("event: done\n"):
                status = "error" if telemetry.get("tool_failed") else "success"
                terminal = True
            elif event.startswith("event: error\n"):
                status = "error"
                terminal = True
                telemetry["reason"] = _reason(event)
            elif event.startswith("event: token\n"):
                telemetry.setdefault("first_token_ms", (perf_counter() - started) * 1000)
            yield event
    except GeneratorExit:
        if not terminal and not telemetry.get("tool_failed"):
            status = "interrupted"
        raise
    finally:
        try:
            close = getattr(iterator, "close", None)
            if close is not None:
                close()
        finally:
            on_finish(status)
