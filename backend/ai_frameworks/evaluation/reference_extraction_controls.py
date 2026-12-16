"""Additional reference extraction controls."""

import asyncio
import json
import hashlib

from collections import Counter
from time import perf_counter
from unittest.mock import patch

from .config import (
    JUDGE_MODEL,
    OLLAMA_BASE_URL,
    EVALUATION_TIMEOUT,
)

from . import reference_claim_extraction as extraction

from .reference_extraction_v2_calibration import (
    build_reference_decomposer_v2,
    EXTRACTION_PROFILE_V2,
)


CONTROL_PROFILE = "reference-extraction-unseen-v1"


CONTROLS = (
    (
        "S01",
        "method-preservation",
        "The backup service encrypts archives using AES-256.",
        True,
        (
            "The backup service encrypts archives using AES-256.",
        ),
    ),
    (
        "S02",
        "temporal-relationship",
        "The payment service validates signatures before processing transactions.",
        True,
        (
            "The payment service validates signatures before processing transactions.",
        ),
    ),
    (
        "S03",
        "independent-capabilities",
        "The monitoring service collects metrics and sends alerts.",
        True,
        (
            "The monitoring service collects metrics.",
            "The monitoring service sends alerts.",
        ),
    ),
    (
        "S04",
        "necessary-condition",
        "The API permits deletion only when administrator approval is present.",
        True,
        (
            "The API permits deletion only when administrator approval is present.",
        ),
    ),
    (
        "S05",
        "conditional-behavior",
        "If the primary server fails, the controller activates the standby server.",
        True,
        (
            "If the primary server fails, the controller activates the standby server.",
        ),
    ),
    (
        "S06",
        "negation-and-uncertainty",
        "The application does not store passwords. The application may cache access tokens.",
        True,
        (
            "The application does not store passwords.",
            "The application may cache access tokens.",
        ),
    ),
    (
        "S07",
        "numerical-constraint",
        "The queue supports at most 500 pending jobs.",
        True,
        (
            "The queue supports at most 500 pending jobs.",
        ),
    ),
    (
        "S08",
        "case-sensitive-identifiers",
        'The filesystem contains a file named "Config.json" and a file named "config.json".',
        True,
        (
            'The filesystem contains a file named "Config.json".',
            'The filesystem contains a file named "config.json".',
        ),
    ),
    (
        "S09",
        "associated-information",
        "The inspection system stores photographs and corresponding inspection reports.",
        True,
        (
            "The inspection system stores photographs.",
            "The inspection system stores corresponding inspection reports.",
        ),
    ),
    (
        "S10",
        "unanswerable",
        "The documentation does not specify the maximum number of sessions.",
        False,
        (),
    ),
    (
        "R05",
        "known-redundancy-regression",
        "Ollama generates local embeddings using nomic-embed-text.",
        True,
        (
            "Ollama generates local embeddings using nomic-embed-text.",
        ),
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


def validate_controls():

    assert len(CONTROLS) == 11

    assert len({
        row[0] for row in CONTROLS
    }) == 11

    assert sum(
        row[3] for row in CONTROLS
    ) == 10

    assert sum(
        len(row[4]) for row in CONTROLS
    ) == 14

    for _, _, reference, answerable, claims in CONTROLS:

        assert reference.strip()

        assert type(answerable) is bool

        assert answerable == bool(claims)

        assert len(set(claims)) == len(claims)

    return True


async def calibrate_reference_controls():

    validate_controls()

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama required.")

    if JUDGE_MODEL != "qwen2.5:3b":
        raise RuntimeError("Qwen judge required.")

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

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

        decomposer = build_reference_decomposer_v2(
            judge
        )

        for fixture_id, category, reference, answerable, expected in CONTROLS:

            start = perf_counter()

            row = {
                "control_profile": CONTROL_PROFILE,
                "profile": EXTRACTION_PROFILE_V2,
                "judge_model": JUDGE_MODEL,
                "fixture_id": fixture_id,
                "category": category,
                "reference": reference,
                "reference_sha256": hashlib.sha256(
                    reference.encode("utf-8")
                ).hexdigest(),
                "answerable": answerable,
                "expected_claims": list(expected),
                "expected_claim_count": len(expected),
                "reference_claims": None,
                "raw_claims": None,
                "actual_claim_count": None,
                "exact_claim_set_match": False,
                "count_match": False,
                "status": "failed",
                "error_type": None,
                "review_required": True,
                "semantic_review": "pending",
                "logical_calls": None,
                "diagnostics": None,
            }

            try:

                with patch.object(
                    extraction,
                    "REFERENCE_EXTRACTION_PROFILE",
                    EXTRACTION_PROFILE_V2,
                ):

                    result = await asyncio.wait_for(
                        extraction.extract_reference_claims(
                            decomposer=decomposer,
                            reference=reference,
                            answerable=answerable,
                        ),
                        timeout=EVALUATION_TIMEOUT,
                    )

                row.update(result)

                actual = result["reference_claims"]

                row["actual_claim_count"] = len(actual)

                row["count_match"] = (
                    len(actual) == len(expected)
                )

                row["exact_claim_set_match"] = (
                    set(actual) == set(expected)
                )

                if not answerable:
                    row["semantic_review"] = "not_applicable"

            except Exception as exc:

                row["error_type"] = type(exc).__name__

            row["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            outcomes.append(row)

            emit("REFERENCE_CONTROL_JSON", row)

    answerable_rows = [
        row for row in outcomes
        if row["answerable"]
    ]

    unseen_rows = [
        row for row in answerable_rows
        if row["fixture_id"].startswith("S")
    ]

    emit(
        "REFERENCE_CONTROL_SUMMARY_JSON",
        {
            "control_profile": CONTROL_PROFILE,
            "profile": EXTRACTION_PROFILE_V2,
            "judge_model": JUDGE_MODEL,
            "total": len(outcomes),
            "answerable": len(answerable_rows),
            "unseen_answerable": len(unseen_rows),
            "statuses": dict(Counter(
                row["status"] for row in outcomes
            )),
            "expected_claim_units": 14,
            "actual_claim_units": sum(
                row["actual_claim_count"] or 0
                for row in answerable_rows
            ),
            "count_matches": sum(
                row["count_match"]
                for row in answerable_rows
            ),
            "exact_claim_set_matches": sum(
                row["exact_claim_set_match"]
                for row in answerable_rows
            ),
            "unseen_exact_matches": sum(
                row["exact_claim_set_match"]
                for row in unseen_rows
            ),
            "completed_logical_calls": sum(
                row["logical_calls"] or 0
                for row in outcomes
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


def run_reference_controls():

    asyncio.run(
        calibrate_reference_controls()
    )
