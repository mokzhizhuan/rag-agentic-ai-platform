"""Server-side checkpoint lifecycle and same-thread operation serialization."""
from contextlib import contextmanager
import hashlib

import psycopg
from .checkpointer import get_checkpoint_conninfo, open_checkpointer
from .threads import build_thread_id


class ThreadBusy(Exception):
    pass


@contextmanager
def locked_thread(owner_sub, conversation_id):
    thread_id = build_thread_id(owner_sub, conversation_id)
    key = int.from_bytes(hashlib.sha256(thread_id.encode()).digest()[:8], "big", signed=True)
    # A separate session holds the lock across SSE yields; closing releases it.
    with psycopg.connect(get_checkpoint_conninfo(), autocommit=True) as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (key,)).fetchone()[0]:
            raise ThreadBusy("Conversation is busy. Try again after generation finishes.")
        try:
            yield thread_id
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (key,))


def delete_checkpoints(thread_id):
    with open_checkpointer() as saver:
        saver.delete_thread(thread_id)


def inspect_checkpoints(thread_id):
    config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
    with open_checkpointer() as saver:
        records = list(saver.list(config, limit=51))
    rows = []
    for record in records[:20]:
        checkpoint = record.checkpoint
        state = checkpoint.get("channel_values", {})
        rows.append({
            "id": checkpoint["id"], "created_at": checkpoint["ts"],
            "turn_id": state.get("turn_id"), "route": state.get("route") or None,
            "execution_path": state.get("execution_path", []),
            "completed": bool(state.get("completed", False)),
        })
    return {"checkpoint_count": min(len(records), 50), "count_capped": len(records) > 50,
            "checkpoints": rows, "storage": "postgresql", "scope": "conversation"}
