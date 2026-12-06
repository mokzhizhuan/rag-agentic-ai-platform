"""Multi-claim calibration using the unchanged ID-V2 judge."""

import os
import json
import asyncio

from collections import Counter
from time import perf_counter

from .judge_calibration_dataset import (
    CALIBRATION_PROFILE,
    CLAIM_CASES,
)

from .judge_calibration_runner import (
    load_calibration_evidence,
    validate_calibration_fixtures,
)

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .id_verification import verify_claims_by_id


BATCH_PROFILE = "case-grouped-v1"


def build_batches():

    groups = {}

    for row in CLAIM_CASES:
        groups.setdefault(row[1], []).append(row)

    batches = list(groups.items())

    if len(batches) != 9:
        raise ValueError("Expected nine calibration batches.")

    if sum(len(rows) for _, rows in batches) != 30:
        raise ValueError("Expected 30 calibration claims.")

    return batches


def classify_verdict(expected, actual):

    if type(actual) is not int or actual not in (0, 1):
        raise ValueError("Invalid returned verdict.")

    if expected == 1:
        return "tp" if actual == 1 else "fn"

    return "tn" if actual == 0 else "fp"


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


async def calibrate_batches(file_path):

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama endpoint required.")

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    evidence = load_calibration_evidence(file_path)

    labels = validate_calibration_fixtures(evidence)

    batches = build_batches()

    counts = Counter({
        "tp": 0,
        "tn": 0,
        "fp": 0,
        "fn": 0,
        "failed": 0,
    })

    successful_batches = 0
    failed_batches = 0
    total_duration = 0.0

    print("Calibration:", CALIBRATION_PROFILE)
    print("Batch profile:", BATCH_PROFILE)
    print("Verification: local-unified-id-v2")
    print("Judge:", JUDGE_MODEL)
    print("Batches:", len(batches))
    print("Application retries: disabled")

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
        )

        for index, (case_id, fixtures) in enumerate(
            batches,
            start=1,
        ):

            batch_id = f"B{index:02d}"

            claims = [
                row[2] for row in fixtures
            ]

            batch_size = len(claims)

            start = perf_counter()

            error_type = None
            validated_results = None

            try:

                # Only claims and evidence are sent.
                # Expected labels remain outside the prompt.

                verdicts = await asyncio.wait_for(
                    verify_claims_by_id(
                        llm=judge,
                        claims=claims,
                        evidence="\n".join(evidence[case_id]),
                        enforce_count=True,
                    ),
                    timeout=EVALUATION_TIMEOUT,
                )

                if len(verdicts) != batch_size:
                    raise ValueError(
                        "Batch verdict count mismatch."
                    )

                temporary = []

                for claim, verdict in zip(claims, verdicts):

                    if verdict["statement"] != claim:
                        raise ValueError(
                            "Batch claim identity mismatch."
                        )

                    actual = verdict["verdict"]

                    if type(actual) is not int or actual not in (0, 1):
                        raise ValueError("Invalid verdict.")

                    reason = verdict["reason"]

                    if not isinstance(reason, str) or not reason.strip():
                        raise ValueError("Missing verdict reason.")

                    temporary.append({
                        "verdict": actual,
                        "reason": reason,
                    })

                validated_results = temporary

            except Exception as exc:

                error_type = type(exc).__name__

                print(
                    "Batch failure:",
                    batch_id,
                    error_type,
                    flush=True,
                )

            duration = round(
                perf_counter() - start,
                3,
            )

            total_duration += duration

            if validated_results is None:
                failed_batches += 1
            else:
                successful_batches += 1

            for position, fixture in enumerate(fixtures):

                claim_id, _, claim, expected = fixture

                actual = None
                reason = None
                status = "failed"
                classification = "failed"

                if validated_results is not None:

                    actual = validated_results[position]["verdict"]

                    reason = validated_results[position]["reason"]

                    classification = classify_verdict(
                        expected,
                        actual,
                    )

                    status = "success"

                counts[classification] += 1

                emit(
                    "JUDGE_CALIBRATION_JSON",
                    {
                        "calibration_profile": CALIBRATION_PROFILE,
                        "batch_profile": BATCH_PROFILE,
                        "verification_profile": "local-unified-id-v2",
                        "judge_model": JUDGE_MODEL,
                        "calibration_id": claim_id,
                        "source_case_id": case_id,
                        "claim": claim,
                        "expected_verdict": expected,
                        "actual_verdict": actual,
                        "reason": reason,
                        "status": status,
                        "classification": classification,
                        "error_type": error_type,
                        "batch_id": batch_id,
                        "batch_size": batch_size,
                        "batch_position": position + 1,
                        "application_retry_policy": "disabled",
                    },
                )

            emit(
                "JUDGE_BATCH_JSON",
                {
                    "batch_id": batch_id,
                    "source_case_id": case_id,
                    "batch_size": batch_size,
                    "status": (
                        "success"
                        if validated_results is not None
                        else "failed"
                    ),
                    "error_type": error_type,
                    "duration_seconds": duration,
                },
            )

    total = len(CLAIM_CASES)

    successful = total - counts["failed"]

    correct = counts["tp"] + counts["tn"]

    emit(
        "JUDGE_CALIBRATION_SUMMARY_JSON",
        {
            "calibration_profile": CALIBRATION_PROFILE,
            "batch_profile": BATCH_PROFILE,
            "verification_profile": "local-unified-id-v2",
            "judge_model": JUDGE_MODEL,
            "total": total,
            "successful": successful,
            "correct": correct,
            "counts": dict(counts),
            "total_batches": len(batches),
            "successful_batches": successful_batches,
            "failed_batches": failed_batches,
            "coverage": successful / total,
            "overall_accuracy": correct / total,
            "completed_accuracy": (
                correct / successful
                if successful else None
            ),
            "supported_claim_recall": (
                counts["tp"] / labels[1]
            ),
            "unsupported_claim_rejection": (
                counts["tn"] / labels[0]
            ),
            "duration_seconds": round(total_duration, 3),
        },
    )


def run_batch_calibration(file_path):

    asyncio.run(calibrate_batches(file_path))
