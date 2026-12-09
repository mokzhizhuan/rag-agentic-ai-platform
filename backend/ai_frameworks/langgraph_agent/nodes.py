
import re
from time import perf_counter

from ai_frameworks.langchain_chains import stream_with_chain
from langgraph.config import get_stream_writer
from chat.providers import GENERAL_PROMPT

from .state import AgentState
from .tools import knowledge_search, calculate


def initialize_node(state: AgentState) -> dict:
    """Initialize the graph execution."""

    return {
        "passages": [],
        "answer": "",
        "tool_result": "",
        "error": "",
        "execution_path": ["initialize"],
    }


def router_node(state: AgentState) -> dict:
    """Choose the next processing node."""

    started = perf_counter()
    question = state["question"].strip().lower()
    mode = state.get("mode", "auto")

    if mode == "rag" or state.get("attachment_passages") or state.get("force_knowledge"):

        route = "knowledge_search"

    elif (
        question.startswith("calculate ")
        or re.fullmatch(r"[\d\s.+*/%()-]+", question)
    ):

        route = "calculator"

    elif mode == "agent":

        route = "knowledge_search"

    elif any(
        keyword in question
        for keyword in (
            "uploaded document",
            "my document",
            "my knowledge base",
            "according to the document",
            "according to my",
        )
    ):

        route = "knowledge_search"

    else:

        route = "general"

    return {
        "route": route,
        "routing_seconds": perf_counter() - started,
        "execution_path": [
            *state["execution_path"],
            "router",
        ],
    }



def knowledge_node(state: AgentState) -> dict:
    """Retrieve authorized documents from pgvector."""

    started = perf_counter()

    document_ids = state.get("document_ids")
    attachment_passages = state.get("attachment_passages")

    if document_ids is not None:

        if attachment_passages:
            raise ValueError(
                "Document scope cannot be combined "
                "with attachment passages."
            )

        passages = knowledge_search(
            state["question"],
            state["owner_sub"],
            document_ids=document_ids,
        )

    else:

        passages = attachment_passages or knowledge_search(
            state["question"],
            state["owner_sub"],
        )

    return {
        "passages": passages,
        "retrieval_seconds": perf_counter() - started,
        "execution_path": [
            *state["execution_path"],
            "knowledge_search",
        ],
    }



def calculator_node(state: AgentState) -> dict:
    """Execute the restricted calculator."""

    expression = state["question"].strip()

    if expression.lower().startswith("calculate "):
        expression = expression[10:].strip()

    try:

        result = calculate(expression)

        answer = f"The result is {result}."

        return {
            "tool_result": result,
            "answer": answer,
            "execution_path": [
                *state["execution_path"],
                "calculator",
            ],
        }

    except (ValueError, SyntaxError, ArithmeticError):

        return {
            "answer": "Unable to calculate this expression.",
            "error": "Invalid arithmetic expression.",
            "execution_path": [
                *state["execution_path"],
                "calculator",
            ],
        }


def general_node(state: AgentState) -> dict:
    """Prepare general AI generation."""

    return {
        "execution_path": [
            *state["execution_path"],
            "general",
        ],
    }


def generate_node(state: AgentState) -> dict:
    """Stream LCEL text from inside the graph and retain the final answer."""
    started = perf_counter()
    first_token_at = None
    writer = get_stream_writer()
    passages = state.get("passages", [])
    route = state["route"]
    if state.get("grounded_evaluation"):
        if (route != "knowledge_search" or state.get("mode") != "rag"
                or state.get("provider") != "ollama" or not state.get("document_ids")
                or state.get("history") or state.get("memory_context") or state.get("attachment_passages")):
            raise ValueError("Invalid grounded graph state.")
        from ai_frameworks.evaluation.grounded_capture import registry_for, generate
        registry = registry_for(state["question"], passages, state["owner_sub"], state["document_ids"])

        def graph_stream(**kwargs):
            # This is the graph's existing LCEL generator, not a second pipeline.
            kwargs.pop("engine")
            kwargs["provider"] = kwargs.pop("provider_override")
            return stream_with_chain(**kwargs)

        answer, performed, status = generate(state["question"], registry, "langchain", graph_stream)
        original = {(p['document_id'], p['chunk_index']): p for p in passages}
        passages = [dict(original[(r['document_id'], r['chunk_index'])], text='\n'.join(r['excerpts'])) for r in registry]
        writer({"text": answer})
        return {"answer": answer, "passages": passages, "grounding_status": status,
                "generation_performed": performed, "execution_path": [*state["execution_path"], "generate"],
                "generation_seconds": perf_counter() - started if performed else None,
                "first_token_seconds": None, "first_token_at": None}
    if route == "calculator":
        answer = state["answer"]
        writer({"text": answer})
    elif route == "knowledge_search" and not passages:
        answer = "I could not find enough information in your uploaded documents to answer that."
        writer({"text": answer})
    else:
        parts = []
        for token in stream_with_chain(
            question=state["question"], passages=passages,
            history=state.get("history", []), provider=state["provider"],
            system_override=GENERAL_PROMPT if route == "general" else None,
            memory_context=state.get("memory_context", ""),
        ):
            if token:
                if first_token_at is None:
                    first_token_at = perf_counter()
                parts.append(token)
                writer({"text": token})
        answer = "".join(parts).strip()
        if not answer:
            raise RuntimeError("AI provider returned an empty answer")
    return {"answer": answer, "execution_path": [*state["execution_path"], "generate"],
            "generation_seconds": perf_counter() - started if first_token_at is not None else None,
            "first_token_seconds": first_token_at - started if first_token_at is not None else None,
            "first_token_at": first_token_at}
