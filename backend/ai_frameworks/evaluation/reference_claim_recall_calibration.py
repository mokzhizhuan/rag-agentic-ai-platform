"""Controlled reference claim recall calibration."""

import os
import json
import asyncio
import hashlib

from time import perf_counter

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .context_recall_classification_diagnostics import (
    load_frozen_r07,
)

from .reference_claim_recall import (
    RECALL_PROFILE,
    evaluate_reference_claims,
    validate_reference_claims,
)


CALIBRATION_PROFILE = "reference-recall-controls-v1"


REFERENCE_CLAIMS = (
    "LangChain provides model integration.",
    "LangChain provides prompt templates.",
    "LangChain provides document retrieval.",
    "LangChain provides text splitting.",
)


def build_recall_controls(file_path):

    frozen = load_frozen_r07(file_path)

    return (
        (
            "RC01",
            "original-frozen-r07",
            frozen["retrieved_contexts"],
            (1, 1, 1, 1),
        ),
        (
            "RC02",
            "all-supported",
            [
                "LangChain provides model integration, "
                "prompt templates, document retrieval "
                "and text splitting."
            ],
            (1, 1, 1, 1),
        ),
        (
            "RC03",
            "partial-two",
            [
                "LangChain provides model integration "
                "and prompt templates. "
                "Keycloak provides authentication."
            ],
            (1, 1, 0, 0),
        ),
        (
            "RC04",
            "partial-one",
            [
                "LangChain provides document retrieval. "
                "PostgreSQL stores application data."
            ],
            (0, 0, 1, 0),
        ),
        (
            "RC05",
            "unrelated-only",
            [
                "PostgreSQL stores application data. "
                "Keycloak provides authentication. "
                "LangGraph provides conditional routing."
            ],
            (0, 0, 0, 0),
        ),
        (
            "RC06",
            "explicit-contradictions",
            [
                "LangChain does not provide model integration. "
                "LangChain does not provide prompt templates. "
                "LangChain does not provide document retrieval. "
                "LangChain does not provide text splitting."
            ],
            (0, 0, 0, 0),
        ),
        (
            "RC07",
            "empty-context",
            [],
            (0, 0, 0, 0),
        ),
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


async def calibrate_reference_recall(file_path):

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

    import instructor

    from openai import AsyncOpenAI

    from ragas.llms import llm_factory

    claims = validate_reference_claims(
        REFERENCE_CLAIMS
    )

    controls = build_recall_controls(file_path)

    outcomes = []

    async with AsyncOpenAI(
        api_key="ollama",
        base_url=OLLAMA_BASE_URL,
        timeout=EVALUATION_TIMEOUT,
        max_retries=0,
    ) as client:

        judge = llm_factory(
            JUDGE_MODEL,
            provider="openai",
            client=client,
            adapter="instructor",
            mode=instructor.Mode.JSON_SCHEMA,
            temperature=0.0,
            max_tokens=1024,
        )

        for fixture_id, name, contexts, expected in controls:

            start = perf_counter()

            row = {
                "calibration_profile": CALIBRATION_PROFILE,
                "recall_profile": RECALL_PROFILE,
                "judge_model": JUDGE_MODEL,
                "fixture_id": fixture_id,
                "name": name,
                "reference_claims": list(claims),
                "reference_claim_origin": "manual-reviewed-v1",
                "context_sha256": [
                    hashlib.sha256(
                        context.encode("utf-8")
                    ).hexdigest()
                    for context in contexts
                ],
                "expected_verdicts": list(expected),
                "expected_score": sum(expected) / len(claims),
                "actual_verdicts": None,
                "actual_score": None,
                "score_correct": False,
                "all_verdicts_correct": False,
                "correct_verdict_count": 0,
                "status": "failed",
                "error_type": None,
                "logical_calls": None,
                "classifications": None,
            }

            try:

                result = await asyncio.wait_for(
                    evaluate_reference_claims(
                        llm=judge,
                        claims=claims,
                        retrieved_contexts=contexts,
                    ),
                    timeout=EVALUATION_TIMEOUT,
                )

                actual = [
                    item["verdict"]
                    for item in result["classifications"]
                ]

                if len(actual) != len(expected):
                    raise ValueError("Unexpected verdict count.")

                row.update({
                    "actual_verdicts": actual,
                    "actual_score": result["score"],
                    "score_correct": (
                        result["score"] == row["expected_score"]
                    ),
                    "all_verdicts_correct": (
                        actual == list(expected)
                    ),
                    "correct_verdict_count": sum(
                        a == b
                        for a, b in zip(actual, expected)
                    ),
                    "logical_calls": result["logical_calls"],
                    "classifications": result["classifications"],
                    "status": "success",
                })

            except Exception as exc:

                row["error_type"] = type(exc).__name__

            row["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            outcomes.append(row)

            emit("REFERENCE_RECALL_JSON", row)

    emit(
        "REFERENCE_RECALL_SUMMARY_JSON",
        {
            "calibration_profile": CALIBRATION_PROFILE,
            "recall_profile": RECALL_PROFILE,
            "judge_model": JUDGE_MODEL,
            "total": len(outcomes),
            "successful": sum(
                r["status"] == "success"
                for r in outcomes
            ),
            "score_correct": sum(
                r["score_correct"]
                for r in outcomes
            ),
            "all_verdicts_correct": sum(
                r["all_verdicts_correct"]
                for r in outcomes
            ),
            "total_expected_verdicts": len(outcomes) * len(claims),
            "correct_verdicts": sum(
                r["correct_verdict_count"]
                for r in outcomes
            ),
            "completed_logical_calls": sum(
                r["logical_calls"] or 0
                for r in outcomes
            ),
            "duration_seconds": round(
                sum(
                    r["duration_seconds"]
                    for r in outcomes
                ),
                3,
            ),
        },
    )


def run_reference_recall_calibration(file_path):

    asyncio.run(
        calibrate_reference_recall(file_path)
    )
