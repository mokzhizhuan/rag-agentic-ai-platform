"""Experimental semantic relationship refinement."""

import asyncio
import hashlib
import json
import os

from collections import Counter
from time import perf_counter
from unittest.mock import patch

from . import id_verification

from .config import (
    JUDGE_MODEL,
    OLLAMA_BASE_URL,
    EVALUATION_TIMEOUT,
)

from .judge_paraphrase_calibration import (
    build_controls,
)

from .reference_claim_recall import (
    validate_single_verdict,
)


REFINEMENT_PROFILE = (
    "id-v2-single-semantic-refinement-v1-experimental"
)

BASELINE_PROFILE = "id-v2-single"

CONTROL_PROFILE = "semantic-refinement-controls-v1"


SEMANTIC_INSTRUCTION = """

Additional semantic verification rules:

Evaluate the meaning of each claim, not just
whether its exact wording appears in the evidence.

1. Identify the entity performing the action,
   the action itself, and the affected entity.

2. Active and passive voice can express the
   same relationship. Accept equivalent wording
   when the semantic roles remain unchanged.

3. Do not reverse the actor and affected entity.

4. A supported specific statement may entail
   a less detailed statement if the latter
   introduces no additional assertion.

5. Do not infer broader guarantees, additional
   mechanisms, exclusivity, or universal claims.

6. Preserve negation, numerical values,
   uncertainty, conditions, and temporal order.

7. Necessary conditions do not automatically
   establish sufficient conditions.

8. Return 1 only when the complete claim is
   supported by the evidence.

9. Return 0 for contradicted claims or claims
   with insufficient supporting evidence.

10. Ensure that your reason and verdict agree.
    Do not acknowledge complete support and
    then reject a claim solely because its
    wording differs.

Examples:

Evidence:
The audit service records configuration changes.

Supported:
Configuration changes are recorded by the audit service.

Unsupported:
Configuration changes record the audit service.

Evidence:
The archive service encrypts records before transmission.

Supported:
Records are encrypted before transmission by the archive service.

Unsupported:
The archive service guarantees records can never be exposed.

Evidence:
The controller operates only when authorization is present.

Unsupported:
Authorization alone guarantees that the controller operates.

Preserve the original claim IDs and required
structured output format.
""".strip()


ADDITIONAL_CONTROLS = (

    (
        "H01",
        "passive-method",
        "Invoices are signed using RSA-2048 by the billing service.",
        "The billing service signs invoices using RSA-2048.",
        1,
    ),

    (
        "H02",
        "entity-reversal",
        "Invoices sign the billing service using RSA-2048.",
        "The billing service signs invoices using RSA-2048.",
        0,
    ),

    (
        "H03",
        "supported-generalization",
        "The scheduler stores execution logs.",
        "The scheduler stores execution logs in PostgreSQL.",
        1,
    ),

    (
        "H04",
        "unsupported-exclusivity",
        "The scheduler stores execution logs only in PostgreSQL.",
        "The scheduler stores execution logs in PostgreSQL.",
        0,
    ),

    (
        "H05",
        "temporal-paraphrase",
        "Requests are validated before execution by the worker.",
        "The worker validates requests before executing them.",
        1,
    ),

    (
        "H06",
        "temporal-reversal",
        "The worker executes requests before validating them.",
        "The worker validates requests before executing them.",
        0,
    ),

    (
        "H07",
        "conditional-paraphrase",
        "A valid certificate is required for the gateway to permit access.",
        "The gateway permits access only when the certificate is valid.",
        1,
    ),

    (
        "H08",
        "necessary-not-sufficient",
        "A valid certificate alone guarantees gateway access.",
        "The gateway permits access only when the certificate is valid.",
        0,
    ),
)


def prepare_controls(file_path):

    original = tuple(
        build_controls(file_path)
    )

    additional = ADDITIONAL_CONTROLS

    controls = original + additional

    if len(controls) != 20:
        raise ValueError("Incorrect control count.")

    if len({
        row[0] for row in controls
    }) != 20:
        raise ValueError("Duplicate control identity.")

    if Counter(
        row[4] for row in controls
    ) != {1: 10, 0: 10}:
        raise ValueError("Invalid control balance.")

    return original, additional


def emit(marker, value):

    print(
        marker + ":",
        json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
        ),
        flush=True,
    )


async def calibrate_refinement(file_path):

    if JUDGE_MODEL != "qwen2.5:3b":
        raise RuntimeError("Qwen calibration judge required.")

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama required.")

    original_instruction = getattr(
        id_verification,
        "ID_VERIFICATION_INSTRUCTION",
        None,
    )

    if not isinstance(original_instruction, str):
        raise RuntimeError(
            "Review active ID-V2 instruction source."
        )

    # Validate the actual prompt reaching the LLM interface.
    # This probe performs no external inference.

    from unittest.mock import AsyncMock
    from types import SimpleNamespace

    probe_claim = "Device A stores records."
    probe_evidence = "Device A stores records."

    probe_marker = "EXPERIMENTAL_BINDING_PROBE"

    async def simulate_generation(prompt, output_schema):

        expected_prefix = (
            original_instruction
            + "\n\n"
            + probe_marker
            + "\n\nINPUT DATA:\n"
        )

        if not prompt.startswith(expected_prefix):
            raise RuntimeError(
                "Refined instruction did not reach the LLM."
            )

        payload_text = prompt[
            len(expected_prefix):
        ]

        payload, _ = json.JSONDecoder().raw_decode(
            payload_text
        )

        if payload != {
            "evidence": probe_evidence,
            "claims": [
                {
                    "claim_id": "C001",
                    "claim": probe_claim,
                }
            ],
        }:
            raise RuntimeError(
                "Probe input identity changed."
            )

        return output_schema(
            verdicts=[
                {
                    "claim_id": "C001",
                    "verdict": 1,
                    "reason": "Synthetic binding probe.",
                }
            ]
        )

    mock_judge = SimpleNamespace(
        agenerate=AsyncMock(
            side_effect=simulate_generation
        )
    )

    with patch.object(
        id_verification,
        "ID_VERIFICATION_INSTRUCTION",
        original_instruction + "\n\n" + probe_marker,
    ):

        probe_result = await id_verification.verify_claims_by_id(
            llm=mock_judge,
            claims=[probe_claim],
            evidence=probe_evidence,
            enforce_count=True,
        )

        validated_probe = validate_single_verdict(
            probe_claim,
            probe_result,
        )

        if validated_probe["verdict"] != 1:
            raise RuntimeError(
                "Binding probe verdict mismatch."
            )

        mock_judge.agenerate.assert_awaited_once()

    if (
        id_verification.ID_VERIFICATION_INSTRUCTION
        != original_instruction
    ):
        raise RuntimeError(
            "Binding probe did not restore instruction."
        )

    print("ACTIVE PROMPT BINDING PROBE: PASS")

    refined_instruction = (
        original_instruction
        + "\n\n"
        + SEMANTIC_INSTRUCTION
    )

    original, additional = prepare_controls(
        file_path
    )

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

        experiments = (
            (
                BASELINE_PROFILE,
                original_instruction,
                additional,
            ),
            (
                REFINEMENT_PROFILE,
                refined_instruction,
                original + additional,
            ),
        )

        for profile, instruction, controls in experiments:

            profile_results = []

            with patch.object(
                id_verification,
                "ID_VERIFICATION_INSTRUCTION",
                instruction,
            ):

                for (
                    case_id,
                    category,
                    claim,
                    evidence,
                    expected,
                ) in controls:

                    row = {
                        "profile": profile,
                        "control_profile": CONTROL_PROFILE,
                        "judge_model": JUDGE_MODEL,
                        "case_id": case_id,
                        "category": category,
                        "claim": claim,
                        "evidence": evidence,
                        "evidence_sha256": hashlib.sha256(
                            evidence.encode("utf-8")
                        ).hexdigest(),
                        "instruction_sha256": hashlib.sha256(
                            instruction.encode("utf-8")
                        ).hexdigest(),
                        "expected_verdict": expected,
                        "actual_verdict": None,
                        "correct": False,
                        "reason": None,
                        "status": "failed",
                        "error_type": None,
                    }

                    start = perf_counter()

                    try:

                        verdicts = await asyncio.wait_for(
                            id_verification.verify_claims_by_id(
                                llm=judge,
                                claims=[claim],
                                evidence=evidence,
                                enforce_count=True,
                            ),
                            timeout=EVALUATION_TIMEOUT,
                        )

                        verified = validate_single_verdict(
                            claim,
                            verdicts,
                        )

                        row.update({
                            "actual_verdict": verified["verdict"],
                            "correct": (
                                verified["verdict"] == expected
                            ),
                            "reason": verified["reason"],
                            "status": "success",
                        })

                    except Exception as exc:

                        row["error_type"] = type(exc).__name__

                    row["duration_seconds"] = round(
                        perf_counter() - start,
                        3,
                    )

                    outcomes.append(row)
                    profile_results.append(row)

                    emit(
                        "SEMANTIC_REFINEMENT_JSON",
                        row,
                    )

            emit(
                "SEMANTIC_REFINEMENT_SUMMARY_JSON",
                {
                    "profile": profile,
                    "judge_model": JUDGE_MODEL,
                    "total": len(profile_results),
                    "statuses": dict(Counter(
                        row["status"]
                        for row in profile_results
                    )),
                    "correct": sum(
                        row["correct"]
                        for row in profile_results
                    ),
                    "positive_correct": sum(
                        row["correct"]
                        for row in profile_results
                        if row["expected_verdict"] == 1
                    ),
                    "negative_correct": sum(
                        row["correct"]
                        for row in profile_results
                        if row["expected_verdict"] == 0
                    ),
                    "incorrect_cases": [
                        row["case_id"]
                        for row in profile_results
                        if not row["correct"]
                    ],
                    "duration_seconds": round(
                        sum(
                            row["duration_seconds"]
                            for row in profile_results
                        ),
                        3,
                    ),
                },
            )

    if (
        id_verification.ID_VERIFICATION_INSTRUCTION
        != original_instruction
    ):
        raise RuntimeError("Original instruction not restored.")

    if len(outcomes) != 28:
        raise RuntimeError("Incomplete calibration.")

    print("ORIGINAL VERIFIER INSTRUCTION RESTORED: PASS")


def run_semantic_refinement(file_path):

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"

    asyncio.run(
        calibrate_refinement(file_path)
    )
