"""Classification-level diagnostics for frozen R07 recall."""

import os
import json
import math
import asyncio
import hashlib
import inspect

from collections import Counter
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .application_evaluator import load_capture_records

from .judge_calibration_dataset import (
    BASELINE_CAPTURE_SHA256,
)


PROFILE = "native-recall-classifications-v1"

TOKEN_BUDGETS = (1024, 1536, 2048)

EXPECTED_REFERENCE = (
    "LangChain provides model integration, "
    "prompt templates, document retrieval "
    "and text splitting."
)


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


def load_frozen_r07(file_path):

    raw = Path(file_path).read_bytes()

    fingerprint = hashlib.sha256(raw).hexdigest()

    if fingerprint != BASELINE_CAPTURE_SHA256:
        raise ValueError("Frozen capture checksum mismatch.")

    records = [
        record
        for record in load_capture_records(file_path)
        if record["case_id"] == "R07-langchain"
    ]

    if len(records) != 5:
        raise ValueError("Expected five frozen R07 records.")

    if {r["engine"] for r in records} != {
        "custom",
        "langchain",
        "langgraph",
        "llamaindex",
        "langflow",
    }:
        raise ValueError("Unexpected framework identities.")

    arguments = [
        {
            "user_input": r["question"],
            "reference": r["reference"],
            "retrieved_contexts": r["retrieved_contexts"],
        }
        for r in records
    ]

    if any(a != arguments[0] for a in arguments):
        raise ValueError("Recall input parity failed.")

    if arguments[0]["reference"] != EXPECTED_REFERENCE:
        raise ValueError("Unexpected reference answer.")

    return arguments[0]


def inspect_classifications(result):

    rows = [
        item.model_dump()
        for item in result.classifications
    ]

    attributions = [
        row["attributed"]
        for row in rows
    ]

    valid_binary = all(
        type(value) is int and value in (0, 1)
        for value in attributions
    )

    duplicate_statements = [
        statement
        for statement, count in Counter(
            row["statement"].strip().casefold()
            for row in rows
        ).items()
        if count > 1
    ]

    numerator = (
        sum(attributions)
        if valid_binary
        else None
    )

    recalculated = (
        numerator / len(rows)
        if rows and valid_binary
        else None
    )

    return {
        "classification_count": len(rows),
        "attributed_count": numerator,
        "binary_attributions_valid": valid_binary,
        "duplicate_statements": duplicate_statements,
        "recalculated_score": recalculated,
        "classifications": rows,
    }


async def diagnose_classifications(file_path):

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

    from ragas.metrics.collections.context_recall.util import (
        ContextRecallPrompt,
        ContextRecallInput,
        ContextRecallOutput,
    )

    arguments = load_frozen_r07(file_path)

    emit(
        "RECALL_FROZEN_INPUT_JSON",
        arguments,
    )

    print("\nACTIVE CONTEXT RECALL UTIL SOURCE")
    print(
        inspect.getsource(
            inspect.getmodule(ContextRecallPrompt)
        )
    )

    emit(
        "RECALL_OUTPUT_SCHEMA_JSON",
        ContextRecallOutput.model_json_schema(),
    )

    input_data = ContextRecallInput(
        question=arguments["user_input"],
        context="\n".join(
            arguments["retrieved_contexts"]
        ),
        answer=arguments["reference"],
    )

    prompt_text = ContextRecallPrompt().to_string(
        input_data
    )

    emit(
        "RECALL_PROMPT_JSON",
        {
            "prompt": prompt_text,
            "sha256": hashlib.sha256(
                prompt_text.encode("utf-8")
            ).hexdigest(),
            "characters": len(prompt_text),
        },
    )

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
            "raw_completions": [],
        }

        try:

            request = json.loads(
                response.request.content
            )

            event["requested_max_tokens"] = request.get(
                "max_tokens"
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

                event["raw_completions"].append(
                    choice.get("message", {}).get("content")
                )

        except Exception as exc:

            event["diagnostic_error"] = type(exc).__name__

        exchanges.append(event)

        emit(
            "RECALL_CLASSIFICATION_HTTP_JSON",
            event,
        )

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

            for budget in TOKEN_BUDGETS:

                exchanges.clear()

                judge = llm_factory(
                    JUDGE_MODEL,
                    provider="openai",
                    client=client,
                    adapter="instructor",
                    mode=instructor.Mode.JSON_SCHEMA,
                    temperature=0.0,
                    max_tokens=budget,
                )

                metric = ContextRecall(llm=judge)

                original_generate = judge.agenerate

                captured = []

                async def observe_generation(
                    prompt,
                    response_model,
                ):

                    if prompt != prompt_text:
                        raise ValueError(
                            "Native prompt identity changed."
                        )

                    if response_model is not ContextRecallOutput:
                        raise ValueError(
                            "Native response schema changed."
                        )

                    result = await original_generate(
                        prompt,
                        response_model,
                    )

                    captured.append(
                        inspect_classifications(result)
                    )

                    return result

                row = {
                    "profile": PROFILE,
                    "case_id": "R07-langchain",
                    "judge_model": JUDGE_MODEL,
                    "max_tokens": budget,
                    "score": None,
                    "status": "failed",
                    "error_type": None,
                    "classification_diagnostics": None,
                    "score_parity": None,
                    "semantic_review": "pending",
                }

                print(
                    "\nTesting output budget:",
                    budget,
                    flush=True,
                )

                start = perf_counter()

                try:

                    with patch.object(
                        judge,
                        "agenerate",
                        new=observe_generation,
                    ):

                        result = await asyncio.wait_for(
                            metric.ascore(**arguments),
                            timeout=EVALUATION_TIMEOUT,
                        )

                    if len(captured) != 1:
                        raise ValueError(
                            "Unexpected classification count."
                        )

                    details = captured[0]

                    row["classification_diagnostics"] = (
                        details
                    )

                    score = float(result.value)

                    if not math.isfinite(score):
                        raise ValueError(
                            "Non-finite recall score."
                        )

                    if not 0.0 <= score <= 1.0:
                        raise ValueError(
                            "Recall score outside valid range."
                        )

                    if not details["binary_attributions_valid"]:
                        raise ValueError(
                            "Non-binary attribution detected."
                        )

                    recalculated = details[
                        "recalculated_score"
                    ]

                    row["score_parity"] = (
                        recalculated is not None
                        and math.isclose(
                            score,
                            recalculated,
                            rel_tol=1e-12,
                            abs_tol=1e-12,
                        )
                    )

                    if not row["score_parity"]:
                        raise ValueError(
                            "Score calculation mismatch."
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

                    if captured:
                        row["classification_diagnostics"] = (
                            captured[-1]
                        )

                row["duration_seconds"] = round(
                    perf_counter() - start,
                    3,
                )

                row["http_response_count"] = len(
                    exchanges
                )

                row["http_responses"] = list(exchanges)

                outcomes.append(row)

                emit(
                    "RECALL_CLASSIFICATION_JSON",
                    row,
                )

    emit(
        "RECALL_CLASSIFICATION_SUMMARY_JSON",
        {
            "profile": PROFILE,
            "total": len(outcomes),
            "successful": sum(
                row["status"] == "success"
                for row in outcomes
            ),
            "failed": sum(
                row["status"] == "failed"
                for row in outcomes
            ),
            "budgets": list(TOKEN_BUDGETS),
            "semantic_review": "pending",
        },
    )


def run_classification_diagnostics(file_path):

    asyncio.run(
        diagnose_classifications(file_path)
    )
