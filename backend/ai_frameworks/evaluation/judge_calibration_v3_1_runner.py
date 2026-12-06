"""Single-claim experimental ID-V3.1 calibration."""

import os
import json
import asyncio
import hashlib

from collections import Counter
from time import perf_counter

from .judge_calibration_dataset import (
    CALIBRATION_PROFILE,
    CLAIM_CASES,
    BASELINE_CAPTURE_SHA256,
)

from .judge_calibration_runner import (
    load_calibration_evidence,
    validate_calibration_fixtures,
)

from .judge_calibration_batch_runner import (
    classify_verdict,
)

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .id_verification_v3_1 import (
    VERIFICATION_PROFILE,
    verify_claims_by_id_v3_1,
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


async def calibrate_judge_v3_1(file_path):

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama required.")

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    evidence = load_calibration_evidence(
        file_path
    )

    labels = validate_calibration_fixtures(
        evidence
    )

    counts = Counter({
        "tp": 0,
        "tn": 0,
        "fp": 0,
        "fn": 0,
        "failed": 0,
    })

    relations = Counter()

    duration = 0.0

    print("Calibration:", CALIBRATION_PROFILE)
    print("Verification:", VERIFICATION_PROFILE)
    print("Judge:", JUDGE_MODEL)
    print("Batch size: 1")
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

        for claim_id, case_id, claim, expected in CLAIM_CASES:

            context = "\n".join(
                evidence[case_id]
            )

            start = perf_counter()

            row = {
                "calibration_profile": CALIBRATION_PROFILE,
                "verification_profile": VERIFICATION_PROFILE,
                "judge_model": JUDGE_MODEL,
                "calibration_id": claim_id,
                "source_case_id": case_id,
                "claim": claim,
                "expected_verdict": expected,
                "actual_verdict": None,
                "relation": None,
                "reason": None,
                "evidence_quotes": [],
                "evidence_ids": [],
                "evidence_profile": "evidence-paragraph-id-v1",
                "evidence_sha256": hashlib.sha256(
                    context.encode("utf-8")
                ).hexdigest(),
                "status": "failed",
                "classification": "failed",
                "error_type": None,
                "error_message": None,
                "batch_size": 1,
                "application_retry_policy": "disabled",
            }

            try:

                results = await asyncio.wait_for(
                    verify_claims_by_id_v3_1(
                        llm=judge,
                        claims=[claim],
                        evidence=context,
                    ),
                    timeout=EVALUATION_TIMEOUT,
                )

                result = results[0]

                if result["statement"] != claim:

                    raise ValueError(
                        "Claim identity mismatch."
                    )

                actual = result["verdict"]

                row.update({
                    "actual_verdict": actual,
                    "relation": result["relation"],
                    "reason": result["reason"],
                    "evidence_quotes": result[
                        "evidence_quotes"
                    ],
                    "evidence_ids": result[
                        "evidence_ids"
                    ],
                    "evidence_profile": result[
                        "evidence_profile"
                    ],
                    "classification": classify_verdict(
                        expected,
                        actual,
                    ),
                    "status": "success",
                })

                relations[result["relation"]] += 1

            except Exception as exc:

                row["error_type"] = type(exc).__name__

                # Preserve bounded diagnostics locally.
                row["error_message"] = str(exc)[:500]

            row["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            duration += row["duration_seconds"]

            counts[row["classification"]] += 1

            emit(
                "JUDGE_CALIBRATION_JSON",
                row,
            )

    total = len(CLAIM_CASES)

    successful = total - counts["failed"]

    correct = counts["tp"] + counts["tn"]

    emit(
        "JUDGE_CALIBRATION_SUMMARY_JSON",
        {
            "calibration_profile": CALIBRATION_PROFILE,
            "verification_profile": VERIFICATION_PROFILE,
            "judge_model": JUDGE_MODEL,
            "capture_sha256": BASELINE_CAPTURE_SHA256,
            "total": total,
            "successful": successful,
            "correct": correct,
            "counts": dict(counts),
            "relations": dict(relations),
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
            "duration_seconds": round(duration, 3),
        },
    )


def run_judge_calibration_v3_1(file_path):

    asyncio.run(
        calibrate_judge_v3_1(file_path)
    )

