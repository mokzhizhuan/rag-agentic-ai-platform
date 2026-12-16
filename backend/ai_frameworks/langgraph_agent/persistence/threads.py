
import hashlib
import json


def build_thread_id(
    owner_sub: str,
    conversation_id: str,
) -> str:
    """
    Generate a deterministic LangGraph thread ID
    scoped to a user and conversation.
    """

    if owner_sub is None or conversation_id is None:
        raise ValueError("User identity and conversation ID are required.")
    owner_sub = str(owner_sub).strip()
    conversation_id = str(conversation_id).strip()

    if not owner_sub:
        raise ValueError("User identity is required.")

    if not conversation_id:
        raise ValueError("Conversation ID is required.")

    raw = json.dumps(
        ["v1", owner_sub, conversation_id],
        separators=(",", ":"),
    )

    digest = hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()

    return f"rag-agent-{digest}"
