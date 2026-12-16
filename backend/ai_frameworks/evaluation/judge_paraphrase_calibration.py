"""Controlled semantic paraphrase calibration for local judges."""

import asyncio
import hashlib
import json

from collections import Counter
from pathlib import Path
from time import perf_counter

from .config import (
    JUDGE_MODEL,
    OLLAMA_BASE_URL,
    EVALUATION_TIMEOUT,
)

from .id_verification import (
    verify_claims_by_id,
)

from .reference_claim_recall import (
    validate_single_verdict,
)


CALIBRATION_PROFILE = "semantic-paraphrase-controls-v1"

PILOT_SHA256 = (
    "56053d5bf4d5c2c3031ddce9d3c2090d"
    "e8f1ba0e65be9fe3359294e5e8c5c43b"
)

MODELS = (
    "qwen2.5:3b",
    "llama3.2",
)


def load_security_evidence(file_path):

    raw = Path(file_path).read_bytes()

    if hashlib.sha256(raw).hexdigest() != PILOT_SHA256:
        raise ValueError("Faithfulness pilot checksum mismatch.")

    text = raw.decode(
        "utf-16"
        if raw.startswith((b"\xff\xfe", b"\xfe\xff"))
        else "utf-8-sig"
    )

    records = [
        json.loads(line.split(":", 1)[1])
        for line in text.splitlines()
        if line.startswith("FAITHFULNESS_JSON:")
    ]

    if len(records) != 14:
        raise ValueError("Incomplete faithfulness pilot.")

    matches = [
        row for row in records
        if row["case_id"] == "R06-secret-management"
        and row["engine"] == "custom"
        and row["origin"] == "frozen-v2-extraction"
    ]

    if len(matches) != 1:
        raise ValueError("Invalid R06 identity.")

    record = matches[0]

    contexts = record["retrieved_contexts"]

    hashes = [
        hashlib.sha256(
            context.encode("utf-8")
        ).hexdigest()
        for context in contexts
    ]

    if hashes != record["context_sha256"]:
        raise ValueError("R06 evidence checksum mismatch.")

    if record["answer_claims"] != [
        "The OpenAI API key is protected using Docker Secrets."
    ]:
        raise ValueError("Original R06 claim changed.")

    return "\n".join(contexts)


def build_controls(file_path):

    security = load_security_evidence(
        file_path
    )

    encryption = (
        "The backup service encrypts stored archives "
        "using AES-256."
    )

    authentication = (
        "The gateway validates access tokens "
        "to authenticate users."
    )

    controls = (
        (
            "P01",
            "active-voice",
            "Docker Secrets protects the OpenAI API key from frontend exposure.",
            security,
            1,
        ),
        (
            "P02",
            "passive-voice",
            "The OpenAI API key is protected using Docker Secrets.",
            security,
            1,
        ),
        (
            "P03",
            "semantic-paraphrase",
            "Docker Secrets is used to protect the OpenAI API key.",
            security,
            1,
        ),
        (
            "P04",
            "entity-reversal",
            "The OpenAI API key protects Docker Secrets.",
            security,
            0,
        ),
        (
            "P05",
            "negation",
            "Docker Secrets does not protect the OpenAI API key.",
            security,
            0,
        ),
        (
            "P06",
            "unsupported-guarantee",
            "Docker Secrets guarantees protection against every possible API key leak.",
            security,
            0,
        ),
        (
            "P07",
            "unseen-active-voice",
            "The backup service encrypts stored archives using AES-256.",
            encryption,
            1,
        ),
        (
            "P08",
            "unseen-passive-voice",
            "Stored archives are encrypted with AES-256 by the backup service.",
            encryption,
            1,
        ),
        (
            "P09",
            "incorrect-method",
            "The backup service encrypts stored archives using AES-128.",
            encryption,
            0,
        ),
        (
            "P10",
            "unseen-negation",
            "The backup service does not encrypt stored archives.",
            encryption,
            0,
        ),
        (
            "P11",
            "unseen-authentication-paraphrase",
            "Users are authenticated by the gateway through access token validation.",
            authentication,
            1,
        ),
        (
            "P12",
            "unsupported-method",
            "The gateway authenticates users through fingerprint recognition.",
            authentication,
            0,
        ),
    )

    assert len(controls) == 12

    assert len({
        row[0] for row in controls
    }) == 12

    assert Counter(
        row[4] for row in controls
    ) == {1: 6, 0: 6}

    return controls


async def calibrate_paraphrases(file_path):

    if JUDGE_MODEL not in MODELS:
        raise ValueError("Unsupported calibration judge.")

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama required.")

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    controls = build_controls(file_path)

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

        for case_id, category, claim, evidence, expected in controls:

            row = {
                "profile": CALIBRATION_PROFILE,
                "verification_profile": "id-v2-single",
                "judge_model": JUDGE_MODEL,
                "case_id": case_id,
                "category": category,
                "claim": claim,
                "evidence": evidence,
                "evidence_sha256": hashlib.sha256(
                    evidence.encode("utf-8")
                ).hexdigest(),
                "expected_verdict": expected,
                "actual_verdict": None,
                "reason": None,
                "correct": False,
                "status": "failed",
                "error_type": None,
            }

            start = perf_counter()

            try:

                verdicts = await asyncio.wait_for(
                    verify_claims_by_id(
                        llm=judge,
                        claims=[claim],
                        evidence=evidence,
                        enforce_count=True,
                    ),
                    timeout=EVALUATION_TIMEOUT,
                )

                validated = validate_single_verdict(
                    claim,
                    verdicts,
                )

                row.update({
                    "actual_verdict": validated["verdict"],
                    "reason": validated["reason"],
                    "correct": (
                        validated["verdict"] == expected
                    ),
                    "status": "success",
                })

            except Exception as exc:

                row["error_type"] = type(exc).__name__

            row["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            outcomes.append(row)

            print(
                "PARAPHRASE_JSON:",
                json.dumps(
                    row,
                    ensure_ascii=True,
                    allow_nan=False,
                ),
                flush=True,
            )

    summary = {
        "profile": CALIBRATION_PROFILE,
        "judge_model": JUDGE_MODEL,
        "total": len(outcomes),
        "statuses": dict(Counter(
            row["status"] for row in outcomes
        )),
        "correct": sum(
            row["correct"] for row in outcomes
        ),
        "positive_correct": sum(
            row["correct"]
            for row in outcomes
            if row["expected_verdict"] == 1
        ),
        "negative_correct": sum(
            row["correct"]
            for row in outcomes
            if row["expected_verdict"] == 0
        ),
        "incorrect_cases": [
            row["case_id"]
            for row in outcomes
            if not row["correct"]
        ],
        "duration_seconds": round(
            sum(
                row["duration_seconds"]
                for row in outcomes
            ),
            3,
        ),
    }

    print(
        "PARAPHRASE_SUMMARY_JSON:",
        json.dumps(
            summary,
            ensure_ascii=True,
            allow_nan=False,
        ),
        flush=True,
    )


def run_paraphrase_calibration(file_path):

    asyncio.run(
        calibrate_paraphrases(file_path)
    )
