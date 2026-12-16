"""Local semantic judge calibration without database writes."""

import os
import json
import asyncio
import hashlib

from pathlib import Path
from collections import Counter
from time import perf_counter

from .judge_calibration_dataset import (
    CALIBRATION_PROFILE,
    CLAIM_CASES,
    BASELINE_CAPTURE_SHA256,
)

from .application_evaluator import load_capture_records

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .id_verification import verify_claims_by_id


def load_calibration_evidence(file_path):

    path = Path(file_path)

    raw = path.read_bytes()

    if hashlib.sha256(raw).hexdigest() != (
        BASELINE_CAPTURE_SHA256
    ):
        raise ValueError("Baseline capture checksum mismatch.")

    records = load_capture_records(path)

    if len(records) != 50:
        raise ValueError("Expected 50 baseline responses.")

    grouped = {}

    for record in records:

        case_id = record["case_id"]

        contexts = record["retrieved_contexts"]

        if case_id in grouped:
            if grouped[case_id] != contexts:
                raise ValueError("Cross-framework evidence mismatch.")
        else:
            grouped[case_id] = contexts

    if len(grouped) != 10:
        raise ValueError("Expected ten benchmark cases.")

    return grouped


def validate_calibration_fixtures(evidence):

    if len(CLAIM_CASES) != 30:
        raise ValueError("Expected 30 calibration claims.")

    identifiers = set()

    for claim_id, case_id, claim, expected in CLAIM_CASES:

        if claim_id in identifiers:
            raise ValueError("Duplicate calibration ID.")

        identifiers.add(claim_id)

        if case_id not in evidence:
            raise ValueError("Missing calibration evidence.")

        if not isinstance(claim, str) or not claim.strip():
            raise ValueError("Invalid calibration claim.")

        if type(expected) is not int or expected not in (0, 1):
            raise ValueError("Invalid expected verdict.")

    labels = Counter(
        row[3] for row in CLAIM_CASES
    )

    if labels != {1: 16, 0: 14}:
        raise ValueError("Unexpected calibration label distribution.")

    return labels


async def calibrate_judge(file_path):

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

    print("Calibration profile:", CALIBRATION_PROFILE)
    print("Judge:", JUDGE_MODEL)
    print("Supported controls:", labels[1])
    print("Unsupported controls:", labels[0])
    print("Verification: existing ID-V2")
    print("Batch size: 1")
    print("Application retries: disabled")

    counts = Counter({
        "tp": 0,
        "tn": 0,
        "fp": 0,
        "fn": 0,
        "failed": 0,
    })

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

            start = perf_counter()

            result = {
                "calibration_profile": CALIBRATION_PROFILE,
                "verification_profile": "local-unified-id-v2",
                "judge_model": JUDGE_MODEL,
                "calibration_id": claim_id,
                "source_case_id": case_id,
                "claim": claim,
                "expected_verdict": expected,
                "actual_verdict": None,
                "reason": None,
                "status": "failed",
                "classification": "failed",
                "error_type": None,
                "batch_size": 1,
                "application_retry_policy": "disabled",
            }

            try:

                # Expected labels are not sent to the judge.

                verdicts = await asyncio.wait_for(
                    verify_claims_by_id(
                        llm=judge,
                        claims=[claim],
                        evidence="\n".join(evidence[case_id]),
                        enforce_count=True,
                    ),
                    timeout=EVALUATION_TIMEOUT,
                )

                actual = verdicts[0]["verdict"]

                classification = (
                    "tp" if expected == 1 and actual == 1
                    else "tn" if expected == 0 and actual == 0
                    else "fp" if expected == 0 and actual == 1
                    else "fn"
                )

                result.update({
                    "actual_verdict": actual,
                    "reason": verdicts[0]["reason"],
                    "status": "success",
                    "classification": classification,
                })

            except Exception as exc:

                result["error_type"] = type(exc).__name__

            result["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            counts[result["classification"]] += 1

            print(
                "JUDGE_CALIBRATION_JSON:",
                json.dumps(
                    result,
                    ensure_ascii=True,
                    allow_nan=False,
                ),
                flush=True,
            )

    total = len(CLAIM_CASES)

    successful = total - counts["failed"]

    correct = counts["tp"] + counts["tn"]

    summary = {
        "calibration_profile": CALIBRATION_PROFILE,
        "judge_model": JUDGE_MODEL,
        "verification_profile": "local-unified-id-v2",
        "total": total,
        "successful": successful,
        "correct": correct,
        "counts": dict(counts),
        "coverage": successful / total,
        "overall_accuracy": correct / total,
        "completed_accuracy": (
            correct / successful if successful else None
        ),
        "supported_claim_recall": counts["tp"] / labels[1],
        "unsupported_claim_rejection": counts["tn"] / labels[0],
    }

    print(
        "JUDGE_CALIBRATION_SUMMARY_JSON:",
        json.dumps(summary, allow_nan=False),
        flush=True,
    )


def run_judge_calibration(file_path):

    asyncio.run(calibrate_judge(file_path))
