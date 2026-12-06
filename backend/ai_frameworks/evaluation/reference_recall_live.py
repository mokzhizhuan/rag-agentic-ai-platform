"""Live experimental recall evaluation using frozen captures."""

import os
import json
import math
import asyncio
import hashlib

from collections import Counter
from time import perf_counter

from .config import (
    JUDGE_MODEL,
    OLLAMA_BASE_URL,
    EVALUATION_TIMEOUT,
)

from .application_evaluator import (
    load_capture_records,
)

from .reviewed_reference_claims import (
    load_approved_manifest,
    resolve_reviewed_claims,
    fingerprint,
)

from .reference_recall_integrated import (
    INTEGRATED_RECALL_PROFILE,
    validate_manifest_identity,
    evaluate_reviewed_recall,
)


LIVE_PROFILE = "reviewed-recall-live-v1"

PILOT_CASES = {
    "R03-django-jwt",
    "R05-embeddings",
    "R06-secret-management",
    "R07-langchain",
    "R09-unanswerable",
}

ENGINES = {
    "custom",
    "langchain",
    "langgraph",
    "llamaindex",
    "langflow",
}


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


def prepare_live_records(
    capture_path,
    manifest_path,
    mode="pilot",
):

    if mode not in ("pilot", "full"):
        raise ValueError("Unsupported evaluation mode.")

    manifest = load_approved_manifest(
        capture_path,
        manifest_path,
    )

    validate_manifest_identity(manifest)

    records = load_capture_records(capture_path)

    if len(records) != 50:
        raise ValueError("Expected 50 frozen captures.")

    cases = {
        row["case_id"]
        for row in manifest["cases"]
    }

    expected_keys = {
        (case_id, engine)
        for case_id in cases
        for engine in ENGINES
    }

    actual_keys = {
        (row["case_id"], row["engine"])
        for row in records
    }

    if actual_keys != expected_keys:
        raise ValueError("Capture identity mismatch.")

    for record in records:

        resolve_reviewed_claims(
            manifest,
            case_id=record["case_id"],
            reference=record["reference"],
            answerable=record["answerable"],
        )

    if mode == "pilot":

        records = [
            row for row in records
            if row["engine"] == "custom"
            and row["case_id"] in PILOT_CASES
        ]

        if len(records) != 5:
            raise ValueError("Incomplete pilot selection.")

    records = sorted(
        records,
        key=lambda row: (
            row["case_id"],
            row["engine"],
        ),
    )

    return manifest, records


async def evaluate_live_recall(
    capture_path,
    manifest_path,
    mode="pilot",
):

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
        raise RuntimeError("Qwen calibration judge required.")

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    manifest, records = prepare_live_records(
        capture_path,
        manifest_path,
        mode,
    )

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

        for record in records:

            claims = resolve_reviewed_claims(
                manifest,
                case_id=record["case_id"],
                reference=record["reference"],
                answerable=record["answerable"],
            )

            contexts = record["retrieved_contexts"]

            evaluation_input = {
                "claims": list(claims),
                "retrieved_contexts": contexts,
            }

            row = {
                "live_profile": LIVE_PROFILE,
                "profile": INTEGRATED_RECALL_PROFILE,
                "mode": mode,
                "judge_model": JUDGE_MODEL,
                "case_id": record["case_id"],
                "engine": record["engine"],
                "answerable": record["answerable"],
                "reference": record["reference"],
                "manifest_sha256": manifest["manifest_sha256"],
                "capture_sha256": manifest["capture_sha256"],
                "context_sha256": record["context_sha256"],
                "input_sha256": fingerprint(evaluation_input),
                "reference_sha256": hashlib.sha256(
                    record["reference"].encode("utf-8")
                ).hexdigest(),
                "reference_claims": list(claims),
                "retrieved_contexts": contexts,
                "reference_claim_count": len(claims),
                "retrieved_context_count": len(contexts),
                "status": "failed",
                "score": None,
                "error_type": None,
                "logical_calls": None,
                "total_attempts": None,
                "supported_claims": None,
                "recovered_claims": None,
                "validation_failure_count": None,
                "classifications": None,
                "semantic_review": "pending",
            }

            start = perf_counter()

            try:

                # Bound the whole evaluation according to
                # its maximum logical application workload.

                timeout = EVALUATION_TIMEOUT * max(
                    1,
                    2 * len(claims),
                )

                result = await asyncio.wait_for(
                    evaluate_reviewed_recall(
                        llm=judge,
                        manifest=manifest,
                        record=record,
                    ),
                    timeout=timeout,
                )

                if result["reference_claim_count"] != len(claims):
                    raise ValueError("Reference denominator changed.")

                if record["answerable"]:

                    score = result["score"]

                    if (
                        result["status"] != "success"
                        or not math.isfinite(score)
                        or not 0.0 <= score <= 1.0
                    ):
                        raise ValueError("Invalid recall result.")

                    if [
                        item["statement"]
                        for item in result["classifications"]
                    ] != list(claims):
                        raise ValueError("Claim identity changed.")

                    if score != (
                        result["supported_claims"] / len(claims)
                    ):
                        raise ValueError("Score parity mismatch.")

                else:

                    if (
                        result["status"] != "not_applicable"
                        or result["score"] is not None
                        or result["logical_calls"] != 0
                        or result["total_attempts"] != 0
                    ):
                        raise ValueError(
                            "Invalid unanswerable result."
                        )

                row.update(result)

                if not record["answerable"]:
                    row["semantic_review"] = "not_applicable"

            except Exception as exc:

                row["error_type"] = type(exc).__name__

            row["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            outcomes.append(row)

            emit("LIVE_RECALL_JSON", row)

    completed = [
        row for row in outcomes
        if row["status"] == "success"
    ]

    emit(
        "LIVE_RECALL_SUMMARY_JSON",
        {
            "live_profile": LIVE_PROFILE,
            "profile": INTEGRATED_RECALL_PROFILE,
            "mode": mode,
            "judge_model": JUDGE_MODEL,
            "manifest_sha256": manifest["manifest_sha256"],
            "total": len(outcomes),
            "statuses": dict(Counter(
                row["status"]
                for row in outcomes
            )),
            "expected_reference_verdicts": sum(
                row["reference_claim_count"]
                for row in outcomes
            ),
            "completed_reference_verdicts": sum(
                len(row["classifications"])
                for row in completed
            ),
            "supported_claims": sum(
                row["supported_claims"]
                for row in completed
            ),
            "completed_logical_calls": sum(
                row["logical_calls"]
                for row in completed
            ),
            "completed_application_attempts": sum(
                row["total_attempts"]
                for row in completed
            ),
            "recovered_claims": sum(
                row["recovered_claims"]
                for row in completed
            ),
            "completed_validation_failures": sum(
                row["validation_failure_count"]
                for row in completed
            ),
            "distinct_inputs": len({
                row["input_sha256"]
                for row in outcomes
            }),
            "mean_successful_recall": (
                sum(
                    row["score"]
                    for row in completed
                ) / len(completed)
                if completed
                else None
            ),
            "duration_seconds": round(
                sum(
                    row["duration_seconds"]
                    for row in outcomes
                ),
                3,
            ),
            "semantic_review": "pending",
        },
    )


def run_live_recall(
    capture_path,
    manifest_path,
    mode="pilot",
):

    asyncio.run(
        evaluate_live_recall(
            capture_path,
            manifest_path,
            mode,
        )
    )
