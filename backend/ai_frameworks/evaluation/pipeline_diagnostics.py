
import os
import hashlib
from urllib.parse import urlparse

from knowledge.models import KnowledgeDocument
from knowledge.embeddings import config

from ai_frameworks.benchmarks.runner import (
    custom_retrieve,
)

from ai_frameworks.langchain_rag import (
    retrieve_passages,
)

from ai_frameworks.langgraph_agent.tools import (
    knowledge_search,
)
from ai_frameworks.llamaindex_rag import (
    retrieve_passages as llamaindex_retrieve_passages,
)

from ai_frameworks.llamaindex_prompts import (
    build_llamaindex_messages,
)
from ai_frameworks.langchain_prompts import (
    build_prompt_inputs,
)

from chat.providers import build_messages


QUESTION = (
    "According to SECTION 2 - AI Frameworks, "
    "what is the difference between LangChain "
    "and LangGraph?"
)

TARGET_FILENAME = "langchain-test.txt"


def fingerprint(value):
    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def verify_local_configuration():

    provider, model = config()

    if provider != "ollama":
        raise RuntimeError(
            "Diagnostics require local Ollama embeddings."
        )

    base_url = os.getenv(
        "OLLAMA_BASE_URL",
        "http://host.docker.internal:11434",
    )

    endpoint = urlparse(base_url)

    if (
        endpoint.scheme != "http"
        or endpoint.hostname != "host.docker.internal"
        or endpoint.port != 11434
        or endpoint.username
        or endpoint.password
    ):
        raise RuntimeError(
            "Unexpected Ollama endpoint."
        )

    print("Embedding provider:", provider)
    print("Embedding model:", model)
    print("Local endpoint verified:", base_url)


def resolve_owner():

    documents = KnowledgeDocument.objects.filter(
        filename__iexact=TARGET_FILENAME,
        status="ready",
    )

    owners = list(
        documents.order_by()
        .values_list("owner_sub", flat=True)
        .distinct()
    )

    if len(owners) != 1:
        raise RuntimeError(
            "Expected exactly one owner for the "
            "selected ready test document."
        )

    print("Matching documents:", documents.count())

    for doc in documents:

        print({
            "document_id": doc.id,
            "filename": doc.filename,
            "chunks": doc.chunk_count,
            "ingestion_engine": doc.ingestion_engine,
            "embedding_provider": doc.embedding_provider,
            "embedding_model": doc.embedding_model,
        })

    return owners[0]


def summarize_passages(passages):

    return [
        {
            "document_id": p["document_id"],
            "filename": p["filename"],
            "page": p["page"],
            "chunk_index": p["chunk_index"],
            "similarity": p["similarity"],
            "chunk_characters": len(p["text"]),
            "context_characters": len(p["text"][:1200]),
            "context_sha256": fingerprint(
                p["text"][:1200]
            ),
        }
        for p in passages
    ]


def passage_signature(passages):

    return [
        (
            p["document_id"],
            p["chunk_index"],
            fingerprint(p["text"][:1200]),
        )
        for p in passages
    ]


def langchain_messages(question, passages):

    prompt, inputs = build_prompt_inputs(
        question=question,
        passages=passages,
        history=[],
        memory_context="",
    )

    role_mapping = {
        "system": "system",
        "human": "user",
        "ai": "assistant",
    }

    return [
        {
            "role": role_mapping[message.type],
            "content": message.content,
        }
        for message in prompt.format_messages(**inputs)
    ]


def run_diagnostics():

    verify_local_configuration()

    owner_sub = resolve_owner()

    retrieval_methods = {
        "custom": custom_retrieve,
        "langchain": retrieve_passages,
        "langgraph": knowledge_search,
        "llamaindex": llamaindex_retrieve_passages,
    }

    results = {}

    for engine, retrieve in retrieval_methods.items():

        print("\n" + "=" * 60)
        print("Engine:", engine)

        passages = retrieve(
            QUESTION,
            owner_sub,
        )

        results[engine] = passages

        print("Retrieved chunks:", len(passages))

        for item in summarize_passages(passages):
            print(item)

    print("\n" + "=" * 60)
    print("RETRIEVAL COMPARISON")

    baseline = passage_signature(
        results["custom"]
    )

    for engine in (
        "langchain",
        "langgraph",
        "llamaindex",
    ):

        signature = passage_signature(
            results[engine]
        )

        print(
            f"Custom vs {engine}:",
            "MATCH" if baseline == signature
            else "DIFFERENT",
        )

    print("\n" + "=" * 60)
    print("PROMPT COMPARISON")

    fixed_passages = results["custom"]

    if not fixed_passages:
        print("No retrieved passages. Prompt test skipped.")
        return

    custom = build_messages(
        QUESTION,
        fixed_passages,
        [],
    )

    langchain = langchain_messages(
        QUESTION,
        fixed_passages,
    )
    llamaindex = [
        {
            "role": message.role.value,
            "content": message.content,
        }
        for message in build_llamaindex_messages(
            QUESTION,
            fixed_passages,
            [],
        )
    ]
    print(
        "Custom vs LlamaIndex message parity:",
        "MATCH" if custom == llamaindex
        else "DIFFERENT",
    )

    print(
        "LlamaIndex system prompt SHA256:",
        fingerprint(llamaindex[0]["content"]),
    )

    print(
        "LlamaIndex system prompt characters:",
        len(llamaindex[0]["content"]),
    )
    print(
        "Message parity:",
        "MATCH" if custom == langchain
        else "DIFFERENT",
    )

    print("Custom message count:", len(custom))
    print("LangChain message count:", len(langchain))

    print(
        "Custom system prompt SHA256:",
        fingerprint(custom[0]["content"]),
    )

    print(
        "LangChain system prompt SHA256:",
        fingerprint(langchain[0]["content"]),
    )

    print(
        "Custom system prompt characters:",
        len(custom[0]["content"]),
    )

    print(
        "LangChain system prompt characters:",
        len(langchain[0]["content"]),
    )

    print("\nDiagnostics completed.")
