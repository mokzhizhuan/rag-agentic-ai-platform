
import os
import json
import hashlib
from datetime import datetime, timezone

from .application_dataset import APPLICATION_TEST_CASES

from .pipeline_diagnostics import (
    resolve_owner,
    verify_local_configuration,
)

from ai_frameworks.benchmarks.runner import (
    _run_benchmark,
)


ENGINES = (
    "custom",
    "langchain",
    "langgraph",
)


def run_application_capture():

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    verify_local_configuration()

    owner_sub = resolve_owner()

    top_k = int(os.getenv("RAG_TOP_K", "2"))

    threshold = float(
        os.getenv("RAG_MIN_SIMILARITY", "0.15")
    )

    model = os.getenv(
        "OLLAMA_CHAT_MODEL",
        "llama3.2",
    )

    case_limit = int(
        os.getenv("RAG_CAPTURE_LIMIT", "1")
    )

    if not 1 <= case_limit <= len(
        APPLICATION_TEST_CASES
    ):
        raise ValueError("Invalid capture limit.")

    print("Generation provider: Ollama")
    print("Generation model:", model)
    print("Top K:", top_k)
    print("Minimum similarity:", threshold)
    print("Cases:", case_limit)

    successful = 0
    failed = 0

    for case in APPLICATION_TEST_CASES[:case_limit]:

        for engine in ENGINES:

            print("\n" + "=" * 60)
            print("Case:", case["id"])
            print("Engine:", engine)

            try:

                result = _run_benchmark(
                    question=case["question"],
                    owner_sub=owner_sub,
                    engine=engine,
                    provider="ollama",
                    capture_context=True,
                )

                # Capture and validate context first.

                contexts = result["retrieved_contexts"]

                if not isinstance(contexts, list):
                    raise RuntimeError(
                        "Invalid context list."
                    )

                if len(contexts) != len(
                    result["sources"]
                ):
                    raise RuntimeError(
                        "Context and source count mismatch."
                    )

                if any(
                    not isinstance(context, str)
                    or not context.strip()
                    or len(context) > 1200
                    for context in contexts
                ):
                    raise RuntimeError(
                        "Invalid retrieved context."
                    )

                answer = result["answer"]

                sources = [
                    {
                        "document_id": source["document_id"],
                        "chunk_index": source["chunk_index"],
                        "similarity": source["similarity"],
                    }
                    for source in result["sources"]
                ]

                context_hashes = [
                    hashlib.sha256(
                        context.encode("utf-8")
                    ).hexdigest()
                    for context in contexts
                ]

                capture = {
                    "case_id": case["id"],
                    "engine": engine,
                    "provider": "ollama",
                    "model": model,
                    "top_k": top_k,
                    "threshold": threshold,
                    "question": case["question"],
                    "reference": case["reference"],
                    "answerable": case["answerable"],
                    "response": answer,
                    "sources": sources,
                    "metrics": result["metrics"],
                    "generation_performed": result[
                        "generation_performed"
                    ],
                    "status": "success",
                    "captured_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "prompt_profile": os.getenv(
                        "RAG_GENERATION_PROMPT_PROFILE",
                        "original-v1",
                    ),
                    "retrieved_contexts": contexts,
                    "context_capture_profile": (
                        "benchmark-passage-v1"
                    ),
                    "context_characters": sum(
                        len(context)
                        for context in contexts
                    ),
                    "context_sha256": context_hashes,
                }

                print("Answer:", answer)
                print("Sources:", sources)
                print("Metrics:", result["metrics"])
                print("Context count:", len(contexts))
                print(
                    "Context characters:",
                    capture["context_characters"],
                )
                print("Context SHA256:", context_hashes)

                print(
                    "CAPTURE_JSON:",
                    json.dumps(
                        capture,
                        ensure_ascii=True,
                        allow_nan=False,
                    ),
                    flush=True,
                )

                successful += 1

            except Exception as exc:

                failed += 1

                print(
                    "CAPTURE_FAILED:",
                    case["id"],
                    engine,
                    type(exc).__name__,
                    flush=True,
                )

    print("\n" + "=" * 60)
    print("CAPTURE SUMMARY")
    print("Successful:", successful)
    print("Failed:", failed)
    print("Total:", successful + failed)

    if failed:
        raise RuntimeError(
            "One or more application captures failed."
        )
