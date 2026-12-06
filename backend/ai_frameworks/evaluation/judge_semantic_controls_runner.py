"""Local controlled semantic verifier comparison."""

import os
import json
import asyncio
import hashlib

from collections import Counter
from time import perf_counter

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .judge_semantic_controls import (
    CONTROL_PROFILE,
    CONTROL_CASES,
    validate_control_cases,
)

from .id_verification import (
    verify_claims_by_id,
)

from .id_verification_v3_1 import (
    verify_claims_by_id_v3_1,
    VERIFICATION_PROFILE,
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


async def calibrate_controls(protocol):

    if protocol not in ("id-v2", "id-v3.1"):
        raise ValueError("Unsupported verification protocol.")

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama required.")

    validate_control_cases()

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    counts = Counter()

    categories = {}

    duration = 0.0

    profile = (
        "local-unified-id-v2"
        if protocol == "id-v2"
        else VERIFICATION_PROFILE
    )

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

        for (
            fixture_id,
            category,
            evidence,
            claim,
            expected_relation,
        ) in CONTROL_CASES:

            start = perf_counter()

            expected = int(
                expected_relation == "entailed"
            )

            row = {
                "control_profile": CONTROL_PROFILE,
                "verification_profile": profile,
                "protocol": protocol,
                "judge_model": JUDGE_MODEL,
                "fixture_id": fixture_id,
                "category": category,
                "claim": claim,
                "evidence": evidence,
                "evidence_sha256": hashlib.sha256(
                    evidence.encode("utf-8")
                ).hexdigest(),
                "expected_relation": expected_relation,
                "expected_verdict": expected,
                "actual_relation": None,
                "actual_verdict": None,
                "reason": None,
                "evidence_ids": [],
                "evidence_quotes": [],
                "binary_correct": False,
                "relation_correct": None,
                "status": "failed",
                "error_type": None,
                "error_message": None,
                "application_retry_policy": "disabled",
            }

            try:

                if protocol == "id-v2":

                    pending = verify_claims_by_id(
                        llm=judge,
                        claims=[claim],
                        evidence=evidence,
                        enforce_count=True,
                    )

                else:

                    pending = verify_claims_by_id_v3_1(
                        llm=judge,
                        claims=[claim],
                        evidence=evidence,
                    )

                results = await asyncio.wait_for(
                    pending,
                    timeout=EVALUATION_TIMEOUT,
                )

                if len(results) != 1:
                    raise ValueError("Unexpected verdict count.")

                result = results[0]

                if result["statement"] != claim:
                    raise ValueError("Claim identity mismatch.")

                actual = result["verdict"]

                if type(actual) is not int or actual not in (0, 1):
                    raise ValueError("Invalid binary verdict.")

                relation = result.get("relation")

                row.update({
                    "actual_verdict": actual,
                    "actual_relation": relation,
                    "reason": result["reason"],
                    "evidence_ids": result.get(
                        "evidence_ids", []
                    ),
                    "evidence_quotes": result.get(
                        "evidence_quotes", []
                    ),
                    "binary_correct": actual == expected,
                    "relation_correct": (
                        relation == expected_relation
                        if protocol == "id-v3.1"
                        else None
                    ),
                    "status": "success",
                })

            except Exception as exc:

                row["error_type"] = type(exc).__name__

                row["error_message"] = str(exc)[:500]

            elapsed = round(
                perf_counter() - start, 3
            )

            row["duration_seconds"] = elapsed

            duration += elapsed

            group = categories.setdefault(
                category, Counter()
            )

            for counter in (counts, group):

                counter["total"] += 1

                counter["successful"] += int(
                    row["status"] == "success"
                )

                counter["binary_correct"] += int(
                    row["binary_correct"]
                )

                if protocol == "id-v3.1":

                    counter["relation_correct"] += int(
                        row["relation_correct"] is True
                    )

                if row["status"] == "success":

                    actual = row["actual_verdict"]

                    if expected == 1:
                        key = "tp" if actual == 1 else "fn"
                    else:
                        key = "fp" if actual == 1 else "tn"

                    counter[key] += 1

                else:

                    counter["failed"] += 1

            emit(
                "SEMANTIC_CONTROL_JSON",
                row,
            )

    emit(
        "SEMANTIC_CONTROL_SUMMARY_JSON",
        {
            "control_profile": CONTROL_PROFILE,
            "verification_profile": profile,
            "protocol": protocol,
            "judge_model": JUDGE_MODEL,
            "counts": dict(counts),
            "categories": {
                key: dict(value)
                for key, value in categories.items()
            },
            "coverage": counts["successful"] / 24,
            "binary_accuracy": counts["binary_correct"] / 24,
            "relation_accuracy": (
                counts["relation_correct"] / 24
                if protocol == "id-v3.1"
                else None
            ),
            "duration_seconds": round(duration, 3),
        },
    )


def run_semantic_controls(protocol="id-v3.1"):

    asyncio.run(
        calibrate_controls(protocol)
    )
