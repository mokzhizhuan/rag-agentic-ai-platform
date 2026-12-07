"""Observe SSE outcomes without claiming provider cancellation."""
def observe_stream(events, telemetry, on_finish):
    status = "error"
    terminal = False
    iterator = iter(events)
    try:
        for event in iterator:
            if event.startswith("event: done\n"):
                status = "error" if telemetry.get("tool_failed") else "success"
                terminal = True
            elif event.startswith("event: error\n"):
                status = "error"
                terminal = True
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
