
from .graph import agent_graph
from .state import AgentState


def create_initial_state(
    question,
    owner_sub,
    provider="ollama",
    mode="auto",
) -> AgentState:

    if not isinstance(question, str):
        raise ValueError("Question must be text.")

    question = question.strip()

    if not 2 <= len(question) <= 1500:
        raise ValueError("Invalid question length.")

    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise ValueError("Document owner is required.")

    if provider not in ("ollama", "openai"):
        raise ValueError("Unsupported provider.")

    if mode not in ("auto", "rag", "agent"):
        raise ValueError("Unsupported mode.")

    return {
        "question": question,
        "owner_sub": owner_sub,
        "provider": provider,
        "mode": mode,
    }


def run_agent(
    question,
    owner_sub,
    provider="ollama",
    mode="auto",
):

    initial_state = create_initial_state(
        question,
        owner_sub,
        provider,
        mode,
    )

    result = agent_graph.invoke(
        initial_state,
        config={"recursion_limit": 12},
    )

    return {
        "engine": "langgraph",
        "route": result["route"],
        "answer": result["answer"],
        "sources": result.get("passages", []),
        "execution_path": result["execution_path"],
        "error": result.get("error", ""),
    }




def stream_agent(
    question,
    owner_sub,
    provider="ollama",
    mode="auto",
    *,
    history=None,
    memory_context="",
    attachment_passages=None,
    force_knowledge=False,
    include_tokens=False,
    thread_id=None,
    document_ids=None,
):
    """Stream LangGraph execution with optional evaluation scope."""

    # Validate internal evaluation restrictions.
    if document_ids is not None:

        if mode != "rag":
            raise ValueError(
                "Document scope requires RAG mode."
            )

        if thread_id is not None:
            raise ValueError(
                "Document scope cannot use persistent threads."
            )

        if attachment_passages:
            raise ValueError(
                "Document scope cannot be combined "
                "with attachment passages."
            )

        if history or memory_context:
            raise ValueError(
                "Scoped evaluation cannot use conversation memory."
            )

    # Initialize graph state.
    initial_state = create_initial_state(
        question,
        owner_sub,
        provider,
        mode,
    )

    initial_state.update(
        history=history or [],
        memory_context=memory_context,
        attachment_passages=attachment_passages or [],
        force_knowledge=force_knowledge,
    )

    # Keep the scope request-local.
    if document_ids is not None:
        initial_state["document_ids"] = document_ids

    # Preserve existing persistent conversation execution.
    if thread_id is not None:

        from .persistence.execution import stream_persistent

        yield from stream_persistent(
            initial_state,
            thread_id,
            include_tokens,
        )

        return

    # Configure graph streaming modes.
    modes = (
        ["updates", "custom"]
        if include_tokens
        else "updates"
    )

    # Execute the actual compiled LangGraph workflow.
    for item in agent_graph.stream(
        initial_state,
        config={"recursion_limit": 12},
        stream_mode=modes,
    ):

        if include_tokens:

            kind, update = item

            if kind == "custom":

                if (
                    isinstance(update, dict)
                    and isinstance(update.get("text"), str)
                ):

                    yield {
                        "token": update["text"],
                    }

                continue

        else:

            update = item

        # Forward completed graph node updates.
        for node_name, data in update.items():

            yield {
                "node": node_name,
                "data": data,
            }


    initial_state = create_initial_state(
        question,
        owner_sub,
        provider,
        mode,
    )

    initial_state.update(
        history=history or [],
        memory_context=memory_context,
        attachment_passages=attachment_passages or [],
        force_knowledge=force_knowledge,
    )

    if document_ids is not None:
        initial_state["document_ids"] = document_ids
