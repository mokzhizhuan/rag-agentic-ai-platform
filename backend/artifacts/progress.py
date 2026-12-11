"""Per-generation progress events, isolated using ContextVar.

Only the generation worker attaches a database callback. Other callers are unaffected.
"""
from contextvars import ContextVar
from typing import Callable, Optional

_sink: ContextVar[Optional[Callable[[str, int], None]]] = ContextVar('artifact_progress_sink', default=None)


def bind_progress(callback):
    last = 0

    def monotonic(stage, percent):
        nonlocal last
        last = max(last, percent)
        callback(stage, last)

    return _sink.set(monotonic)


def reset_progress(token):
    _sink.reset(token)


def report_progress(stage: str, percent: int):
    callback = _sink.get()
    if callback is not None:
        callback(str(stage)[:140], max(0, min(99, int(percent))))
