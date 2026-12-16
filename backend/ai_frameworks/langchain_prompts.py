
from langchain_core.prompts import (
    ChatPromptTemplate,
    MessagesPlaceholder,
)

from langchain_core.messages import (
    HumanMessage,
    AIMessage,
)

from chat.providers import (
    SYSTEM_PROMPT,
    GENERAL_PROMPT,
)


from chat.prompt_security import DATA_POLICY, user_payload


# Document-grounded RAG prompt.
RAG_PROMPT_TEMPLATE = ChatPromptTemplate.from_messages([
    (
        "system",
        "{system_prompt}"
    ),

    MessagesPlaceholder(
        variable_name="history",
        optional=True,
    ),

    ("human", "{question}"),
])


# General AI and research prompt.
GENERAL_PROMPT_TEMPLATE = ChatPromptTemplate.from_messages([
    (
        "system",
        "{system_prompt}"
    ),

    MessagesPlaceholder(
        variable_name="history",
        optional=True,
    ),

    ("human", "{question}"),
])


def format_passages(passages):
    """Format retrieved passages with citation numbers."""

    return "\n\n".join(
        f'[{i}] Document: {p["filename"]}'
        f' | page: {p["page"] or "N/A"}'
        f' | chunk: {p["chunk_index"]}\n'
        f'{p["text"][:1200]}'

        for i, p in enumerate(passages, 1)
    )


def format_history(history):
    """Convert Django conversation messages to LangChain."""

    messages = []

    for item in history[-4:]:

        if item.role == "user":

            messages.append(
                HumanMessage(
                    content=item.content[:1200]
                )
            )

        elif item.role == "assistant":

            messages.append(
                AIMessage(
                    content=item.content[:1200]
                )
            )

    return messages


def build_prompt_inputs(
    question,
    passages,
    history,
    system_override=None,
    memory_context="",
):
    """Select a prompt and prepare its input variables."""

    if system_override is not None:

        return GENERAL_PROMPT_TEMPLATE, {
            "system_prompt": system_override + (DATA_POLICY if memory_context else ""),
            "memory_context": "",
            "history": [],
            "question": user_payload(question, (), memory_context),
        }

    return RAG_PROMPT_TEMPLATE, {
        "system_prompt": SYSTEM_PROMPT + (DATA_POLICY if passages or memory_context else ""),
        "context": "",
        "memory_context": "",
        "history": format_history(history),
        "question": user_payload(question, passages, memory_context),
    }
