
from .runner import stream_agent


def stream_graph_events(
    question,
    owner_sub,
    provider="ollama",
    mode="auto",
    **context,
):
    """
    Convert LangGraph node updates into application events.

    Only explicitly selected fields are exposed.
    """

    for update in stream_agent(
        question=question,
        owner_sub=owner_sub,
        provider=provider,
        mode=mode,
        include_tokens=True,
        **context,
    ):
        if "token" in update:
            yield {"type": "token", "payload": {"text": update["token"]}}
            continue
        node = update["node"]
        data = update.get("data") or {}

        # Report actual completed graph nodes.
        yield {
            "type": "graph_node",
            "payload": {
                "node": node,
                "status": "completed",
            },
        }

        # Report the selected route.
        if node == "router":

            yield {
                "type": "graph_route",
                "payload": {
                    "route": data.get("route"),
                },
            }

        # Return authorized document sources.
        elif node == "knowledge_search":

            yield {
                "type": "graph_sources",
                "payload": {
                    "sources": data.get("passages", []),
                },
            }

        # Report calculator validation errors.
        elif node == "calculator":

            if data.get("error"):

                yield {
                    "type": "graph_tool_error",
                    "payload": {
                        "message": data["error"],
                    },
                }

        # Return the completed answer.
        elif node == "generate":

            yield {
                "type": "graph_answer",
                "payload": {
                    "answer": data.get("answer", ""),
                    "execution_path": data.get(
                        "execution_path",
                        [],
                    ),
                },
            }
