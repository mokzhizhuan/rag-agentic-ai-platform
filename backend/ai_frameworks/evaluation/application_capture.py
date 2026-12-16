
import os
import json
import hashlib
import math
from datetime import datetime, timezone

from .application_dataset import APPLICATION_TEST_CASES
from .dataset_scope import resolve_evaluation_scope
from .pipeline_diagnostics import (
    resolve_owner,
    verify_local_configuration,
)

from ai_frameworks.benchmarks.runner import (
    _run_benchmark,
    BENCHMARK_ENGINES,
    DEFAULT_BENCHMARK_ENGINES,
)

from ai_frameworks.benchmarks.langflow_runner import (
    is_langflow_benchmark_enabled,
)

from ai_frameworks.langflow.config import (
    is_langflow_enabled,
)


DEFAULT_ENGINES = DEFAULT_BENCHMARK_ENGINES

ENGINES = BENCHMARK_ENGINES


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
    if not 1 <= top_k <= 20:
        raise ValueError("Invalid capture Top K.")

    if not math.isfinite(threshold) or not -1 <= threshold <= 1:
        raise ValueError("Invalid capture similarity threshold.")
    model = os.getenv(
        "OLLAMA_CHAT_MODEL",
        "llama3.2",
    )

    case_ids = os.getenv(
        "RAG_CAPTURE_CASE_IDS", ""
    ).strip()

    engine_names = os.getenv(
        "RAG_CAPTURE_ENGINES", ""
    ).strip()

    selected_engines = (
        tuple(
            name.strip()
            for name in engine_names.split(",")
        )
        if engine_names
        else DEFAULT_ENGINES
    )

    if (
        not selected_engines
        or len(set(selected_engines)) != len(selected_engines)
        or any(
            engine not in ENGINES
            for engine in selected_engines
        )
    ):
        raise ValueError("Invalid capture engines.")
    if "langflow" in selected_engines:

        if not is_langflow_enabled():
            raise RuntimeError(
                "Langflow integration is disabled."
            )

        if not is_langflow_benchmark_enabled():
            raise RuntimeError(
                "Langflow benchmarking is disabled."
            )
    if case_ids:

        requested_ids = [
            value.strip()
            for value in case_ids.split(",")
        ]

        cases_by_id = {
            case["id"]: case
            for case in APPLICATION_TEST_CASES
        }

        if (
            len(set(requested_ids)) != len(requested_ids)
            or any(
                case_id not in cases_by_id
                for case_id in requested_ids
            )
        ):
            raise ValueError("Invalid capture case IDs.")

        selected_cases = [
            cases_by_id[case_id]
            for case_id in requested_ids
        ]

    else:

        case_limit = int(
            os.getenv("RAG_CAPTURE_LIMIT", "1")
        )

        if not 1 <= case_limit <= len(
            APPLICATION_TEST_CASES
        ):
            raise ValueError("Invalid capture limit.")

        selected_cases = APPLICATION_TEST_CASES[:case_limit]

    document_ids, scope_metadata = resolve_evaluation_scope(
        owner_sub
    )

    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )

    print(
        "Retrieval scope:",
        scope_metadata["retrieval_scope_profile"],
    )

    print(
        "Dataset SHA256:",
        scope_metadata["dataset_sha256"],
    )


    print("Generation provider: Ollama")
    print("Generation model:", model)
    print("Top K:", top_k)
    print("Minimum similarity:", threshold)
    print("Cases:", len(selected_cases))
    print("Engines:", selected_engines)

    successful = 0
    failed = 0

    for case in selected_cases:

        for engine in selected_engines:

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
                    **scope_kwargs,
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

                if document_ids is not None:

                    allowed_documents = set(document_ids)

                    if any(
                        type(source["document_id"]) is not int
                        or source["document_id"]
                        not in allowed_documents
                        for source in sources
                    ):

                        raise RuntimeError(
                            "Captured source violates "
                            "evaluation document scope."
                        )

                    current_ids, current_metadata = (
                        resolve_evaluation_scope(owner_sub)
                    )

                    if (
                        current_ids != document_ids
                        or current_metadata != scope_metadata
                    ):

                        raise RuntimeError(
                            "Evaluation dataset changed "
                            "during capture."
                        )

                capture = {
                    **scope_metadata,
                    "case_id": case["id"],
                    "engine": engine,
                    "provider": "ollama",
                    "model": (
                        result["model"]
                        if engine == "langflow"
                        else model
                    ),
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
                    "prompt_profile": (
                        "langflow-workflow-v1"
                        if engine == "langflow"
                        else os.getenv(
                            "RAG_GENERATION_PROMPT_PROFILE",
                            "original-v1",
                        )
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
