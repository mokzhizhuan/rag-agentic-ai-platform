"""Local diagnostics for native context recall."""

import os
import json
import math
import asyncio
import hashlib

from time import perf_counter

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .application_evaluator import load_capture_records


DIAGNOSTIC_PROFILE = "native-recall-diagnostics-v1"


def emit(marker, record):

    print(
        marker + ":",
        json.dumps(
            record,
            ensure_ascii=True,
            allow_nan=False,
        ),
        flush=True,
    )


async def diagnose_context_recall(file_path):

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama required.")

    if JUDGE_MODEL != "qwen2.5:3b":
        raise RuntimeError("Original Qwen judge required.")

    import httpx
    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import ContextRecall

    records = [
        record
        for record in load_capture_records(file_path)
        if record["case_id"] == "R07-langchain"
    ]

    if len(records) != 5:
        raise ValueError("Expected five R07 records.")

    if len({r["engine"] for r in records}) != 5:
        raise ValueError("Duplicate framework identity.")

    exchanges = []

    async def capture_response(response):

        if not response.request.url.path.endswith(
            "/chat/completions"
        ):
            return

        await response.aread()

        event = {
            "http_status": response.status_code,
            "finish_reasons": [],
            "usage": {},
            "requested_max_tokens": None,
            "content_characters": [],
        }

        try:

            request_data = json.loads(
                response.request.content
            )

            event["requested_max_tokens"] = (
                request_data.get("max_tokens")
            )

            event["requested_max_completion_tokens"] = (
                request_data.get("max_completion_tokens")
            )

            event["request_sha256"] = hashlib.sha256(
                response.request.content
            ).hexdigest()

            data = response.json()

            event["usage"] = data.get("usage") or {}

            for choice in data.get("choices", []):

                event["finish_reasons"].append(
                    choice.get("finish_reason")
                )

                content = (
                    choice.get("message", {}).get("content")
                )

                event["content_characters"].append(
                    len(content)
                    if isinstance(content, str)
                    else None
                )

        except Exception as exc:

            event["diagnostic_error"] = type(exc).__name__

        exchanges.append(event)

        emit("RECALL_HTTP_JSON", event)

    outcomes = []

    async with httpx.AsyncClient(
        timeout=EVALUATION_TIMEOUT,
        event_hooks={
            "response": [capture_response],
        },
    ) as http_client:

        async with AsyncOpenAI(
            api_key="ollama",
            base_url=OLLAMA_BASE_URL,
            timeout=EVALUATION_TIMEOUT,
            max_retries=0,
            http_client=http_client,
        ) as client:

            judge = llm_factory(
                JUDGE_MODEL,
                provider="openai",
                client=client,
                adapter="instructor",
                mode=instructor.Mode.JSON_SCHEMA,
                temperature=0.0,
            )

            model_args = getattr(
                judge, "model_args", {}
            )

            emit(
                "RECALL_CONFIG_JSON",
                {
                    "profile": DIAGNOSTIC_PROFILE,
                    "judge": JUDGE_MODEL,
                    "judge_class": type(judge).__name__,
                    "temperature": model_args.get(
                        "temperature"
                    ),
                    "top_p": model_args.get("top_p"),
                    "max_tokens": model_args.get(
                        "max_tokens"
                    ),
                    "application_retry": False,
                    "sdk_max_retries": 0,
                },
            )

            metric = ContextRecall(llm=judge)

            for record in records:

                exchanges.clear()

                arguments = {
                    "user_input": record["question"],
                    "reference": record["reference"],
                    "retrieved_contexts": record[
                        "retrieved_contexts"
                    ],
                }

                fingerprint = hashlib.sha256(
                    json.dumps(
                        arguments,
                        sort_keys=True,
                        ensure_ascii=False,
                    ).encode("utf-8")
                ).hexdigest()

                row = {
                    "profile": DIAGNOSTIC_PROFILE,
                    "case_id": record["case_id"],
                    "engine": record["engine"],
                    "judge_model": JUDGE_MODEL,
                    "input_sha256": fingerprint,
                    "context_sha256": record[
                        "context_sha256"
                    ],
                    "score": None,
                    "status": "failed",
                    "error_type": None,
                }

                start = perf_counter()

                print(
                    "\nEvaluating:",
                    record["engine"],
                    flush=True,
                )

                try:

                    result = await asyncio.wait_for(
                        metric.ascore(**arguments),
                        timeout=EVALUATION_TIMEOUT,
                    )

                    score = float(result.value)

                    if not math.isfinite(score):
                        raise ValueError(
                            "Non-finite recall score."
                        )

                    if not 0.0 <= score <= 1.0:
                        raise ValueError(
                            "Invalid recall score."
                        )

                    row["score"] = score
                    row["status"] = "success"

                except Exception as exc:

                    row["error_type"] = type(exc).__name__

                    row["exception_module"] = (
                        type(exc).__module__
                    )

                    row["exception_attributes"] = sorted(
                        vars(exc).keys()
                    )

                row["duration_seconds"] = round(
                    perf_counter() - start,
                    3,
                )

                row["http_responses"] = list(exchanges)

                row["http_response_count"] = len(
                    exchanges
                )

                outcomes.append(row)

                emit("RECALL_DIAGNOSTIC_JSON", row)

    successful = sum(
        row["status"] == "success"
        for row in outcomes
    )

    emit(
        "RECALL_DIAGNOSTIC_SUMMARY_JSON",
        {
            "profile": DIAGNOSTIC_PROFILE,
            "total": len(outcomes),
            "successful": successful,
            "failed": len(outcomes) - successful,
            "distinct_inputs": len({
                row["input_sha256"]
                for row in outcomes
            }),
            "http_responses": sum(
                row["http_response_count"]
                for row in outcomes
            ),
        },
    )


def run_context_recall_diagnostics(file_path):

    asyncio.run(
        diagnose_context_recall(file_path)
    )
