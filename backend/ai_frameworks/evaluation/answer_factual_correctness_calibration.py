"""Controlled live bidirectional factual correctness calibration."""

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

from .application_evaluator import load_capture_records
from .judge_calibration_dataset import BASELINE_CAPTURE_SHA256
from .reviewed_reference_claims import (
    load_approved_manifest,
    resolve_reviewed_claims,
)
from .answer_factual_correctness import (
    FACTUAL_CORRECTNESS_PROFILE,
    evaluate_factual_correctness,
    evaluate_reviewed_factual_correctness,
)


CALIBRATION_PROFILE = "factual-correctness-calibration-v1"

EXTRACTION_SHA256 = (
    "3a6dbcf8c501229fff8219404c18afbab"
    "f14d3d1a35274ca77b61fd5503eac99"
)

EXTRACTION_PROFILE = (
    "answer-extraction-hybrid-v2-experimental"
)

PILOT_KEYS = {
    ("R01-framework-comparison", "custom"),
    ("R01-framework-comparison", "langchain"),
    ("R01-framework-comparison", "langgraph"),
    ("R01-framework-comparison", "llamaindex"),
    ("R01-framework-comparison", "langflow"),
    ("R05-embeddings", "langflow"),
    ("R06-secret-management", "custom"),
    ("R10-textnode", "custom"),
}

REVIEWED_REFUSALS = {
    ("R01-framework-comparison", "langgraph"),
    ("R01-framework-comparison", "llamaindex"),
}


def sha256_text(text):
    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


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


def prepare_calibration(
    capture_path,
    manifest_path,
    extraction_path,
):

    capture = Path(capture_path)

    if hashlib.sha256(
        capture.read_bytes()
    ).hexdigest() != BASELINE_CAPTURE_SHA256:
        raise ValueError("Frozen capture mismatch.")

    manifest = load_approved_manifest(
        capture_path,
        manifest_path,
    )

    raw = Path(extraction_path).read_bytes()

    if hashlib.sha256(raw).hexdigest() != EXTRACTION_SHA256:
        raise ValueError("Extraction artifact mismatch.")

    text = raw.decode(
        "utf-16"
        if raw.startswith((b"\xff\xfe", b"\xfe\xff"))
        else "utf-8-sig"
    )

    extracted = [
        json.loads(line.split(":", 1)[1])
        for line in text.splitlines()
        if line.startswith("ANSWER_EXTRACTION_JSON:")
    ]

    records = load_capture_records(capture_path)

    index = {
        (row["case_id"], row["engine"]): row
        for row in records
    }

    if len(records) != 50 or len(index) != 50:
        raise ValueError("Invalid frozen capture count.")

    keys = {
        (row["case_id"], row["engine"])
        for row in extracted
    }

    if len(extracted) != 8 or keys != PILOT_KEYS:
        raise ValueError("Invalid pilot identities.")

    if sum(row["claim_count"] for row in extracted) != 17:
        raise ValueError("Extraction denominator mismatch.")

    workload = []

    for row in extracted:

        key = (row["case_id"], row["engine"])

        original = index[key]

        if row["profile"] != EXTRACTION_PROFILE:
            raise ValueError("Unexpected extraction profile.")

        if row["response"] != original["response"]:
            raise ValueError("Response identity mismatch.")

        if row["response_sha256"] != sha256_text(
            original["response"]
        ):
            raise ValueError("Response fingerprint mismatch.")

        if row["prompt_profile"] != original["prompt_profile"]:
            raise ValueError("Prompt identity mismatch.")

        references = resolve_reviewed_claims(
            manifest,
            case_id=original["case_id"],
            reference=original["reference"],
            answerable=original["answerable"],
        )

        confirmed_refusal = key in REVIEWED_REFUSALS

        if confirmed_refusal and (
            row["status"] != "no_claims"
            or row["answer_claims"]
        ):
            raise ValueError("Reviewed refusal changed.")

        workload.append({
            "origin": "frozen-v2-extraction",
            "case_id": key[0],
            "engine": key[1],
            "record": original,
            "extraction": row,
            "reference_claims": list(references),
            "answerable": original["answerable"],
            "confirmed_refusal": confirmed_refusal,
            "expected_score": None,
            "expected_status": None,
        })

    # Synthetic controls do not use application references.

    first = "Device A stores records."
    second = "Device A encrypts records."
    unsupported = "Device A supports teleportation."
    incorrect = "Device A does not store records."

    references = [first, second]

    controls = [
        ("C01-complete",
         references, references, True, False,
         "candidate_ready", 1.0, "success",
         [1, 1], [1, 1]),

        ("C02-incomplete",
         [first], references, True, False,
         "candidate_ready", 2 / 3, "success",
         [1], [1, 0]),

        ("C03-additional",
         references + [unsupported], references,
         True, False, "candidate_ready",
         0.8, "success",
         [1, 1, 0], [1, 1]),

        ("C04-mixed",
         [first, unsupported], references,
         True, False, "candidate_ready",
         0.5, "success",
         [1, 0], [1, 0]),

        ("C05-incorrect",
         [incorrect, unsupported], references,
         True, False, "candidate_ready",
         0.0, "success",
         [0, 0], [0, 0]),

        ("C06-refusal",
         [], references, True, True,
         "no_claims", 0.0, "success",
         [], []),

        ("C07-empty-extraction",
         [], references, True, False,
         "no_claims", None, "undefined",
         [], []),

        ("C08-unanswerable",
         [], [], False, False,
         "no_claims", None, "not_applicable",
         [], []),
    ]

    for (
        case_id, claims, refs, answerable,
        refusal, status, expected_score,
        expected_status, expected_precision,
        expected_recall,
    ) in controls:

        workload.append({
            "origin": "synthetic-control",
            "case_id": case_id,
            "engine": "synthetic",
            "record": None,
            "extraction": {
                "profile": "manual-control-claims-v1",
                "status": status,
                "answer_claims": list(claims),
                "claim_count": len(claims),
                "review_required": False,
            },
            "reference_claims": list(refs),
            "answerable": answerable,
            "confirmed_refusal": refusal,
            "expected_score": expected_score,
            "expected_status": expected_status,
            "expected_precision_verdicts": expected_precision,
            "expected_recall_verdicts": expected_recall,
        })

    if len(workload) != 16:
        raise ValueError("Invalid workload count.")

    return manifest, workload


async def calibrate_factual_correctness(
    capture_path,
    manifest_path,
    extraction_path,
):

    if JUDGE_MODEL != "qwen2.5:3b":
        raise RuntimeError("Selected local judge required.")

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama required.")

    manifest, workload = prepare_calibration(
        capture_path,
        manifest_path,
        extraction_path,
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

        for item in workload:

            extraction = item["extraction"]
            original = item["record"]

            row = {
                "calibration_profile": CALIBRATION_PROFILE,
                "profile": FACTUAL_CORRECTNESS_PROFILE,
                "judge_model": JUDGE_MODEL,
                "origin": item["origin"],
                "case_id": item["case_id"],
                "engine": item["engine"],
                "answerable": item["answerable"],
                "confirmed_refusal": item["confirmed_refusal"],
                "answer_claims": extraction["answer_claims"],
                "reference_claims": item["reference_claims"],
                "extraction_profile": extraction["profile"],
                "extraction_status": extraction["status"],
                "manifest_sha256": (
                    manifest["manifest_sha256"]
                    if original else None
                ),
                "capture_sha256": (
                    BASELINE_CAPTURE_SHA256
                    if original else None
                ),
                "extraction_artifact_sha256": (
                    EXTRACTION_SHA256
                    if original else None
                ),
                "response": (
                    original["response"] if original else None
                ),
                "response_sha256": (
                    sha256_text(original["response"])
                    if original else None
                ),
                "reference": (
                    original["reference"] if original else None
                ),
                "expected_score": item["expected_score"],
                "expected_status": item["expected_status"],
                "expected_precision_verdicts": item.get(
                    "expected_precision_verdicts"
                ),
                "expected_recall_verdicts": item.get(
                    "expected_recall_verdicts"
                ),
                "status": "failed",
                "score": None,
                "precision": None,
                "recall": None,
                "precision_classifications": [],
                "recall_classifications": [],
                "logical_calls": None,
                "total_attempts": None,
                "error_type": None,
                "semantic_review": "pending",
            }

            start = perf_counter()

            try:

                if original is not None:

                    operation = evaluate_reviewed_factual_correctness(
                        llm=judge,
                        manifest=manifest,
                        record=original,
                        extraction=extraction,
                        confirmed_refusal=item["confirmed_refusal"],
                    )

                else:

                    operation = evaluate_factual_correctness(
                        llm=judge,
                        extraction=extraction,
                        reference_claims=item["reference_claims"],
                        answerable=item["answerable"],
                        confirmed_refusal=item["confirmed_refusal"],
                    )

                timeout = EVALUATION_TIMEOUT * max(
                    1,
                    2 * (
                        extraction["claim_count"]
                        + len(item["reference_claims"])
                    ),
                )

                result = await asyncio.wait_for(
                    operation,
                    timeout=timeout,
                )

                row.update(result)

            except Exception as exc:

                row["error_type"] = type(exc).__name__

            if item["origin"] == "synthetic-control":

                actual_precision = [
                    value["verdict"]
                    for value in row["precision_classifications"]
                ]

                actual_recall = [
                    value["verdict"]
                    for value in row["recall_classifications"]
                ]

                expected = item["expected_score"]

                score_match = (
                    row["score"] is None
                    if expected is None
                    else row["score"] is not None
                    and abs(row["score"] - expected) < 1e-9
                )

                row["control_pass"] = (
                    row["status"] == item["expected_status"]
                    and score_match
                    and actual_precision == item[
                        "expected_precision_verdicts"
                    ]
                    and actual_recall == item[
                        "expected_recall_verdicts"
                    ]
                )

            row["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            outcomes.append(row)

            emit("FACTUAL_CORRECTNESS_JSON", row)

    controls = [
        row for row in outcomes
        if row["origin"] == "synthetic-control"
    ]

    emit(
        "FACTUAL_CORRECTNESS_SUMMARY_JSON",
        {
            "calibration_profile": CALIBRATION_PROFILE,
            "profile": FACTUAL_CORRECTNESS_PROFILE,
            "judge_model": JUDGE_MODEL,
            "records": len(outcomes),
            "statuses": dict(Counter(
                row["status"] for row in outcomes
            )),
            "completed_precision_verdicts": sum(
                len(row["precision_classifications"])
                for row in outcomes
            ),
            "completed_recall_verdicts": sum(
                len(row["recall_classifications"])
                for row in outcomes
            ),
            "completed_logical_calls": sum(
                row["logical_calls"] or 0
                for row in outcomes
            ),
            "completed_application_attempts": sum(
                row["total_attempts"] or 0
                for row in outcomes
            ),
            "synthetic_controls": len(controls),
            "synthetic_controls_passed": sum(
                row["control_pass"] for row in controls
            ),
            "incorrect_controls": [
                row["case_id"] for row in controls
                if not row["control_pass"]
            ],
            "provisional_scores": sum(
                bool(row.get("score_provisional"))
                for row in outcomes
            ),
            "duration_seconds": round(
                sum(row["duration_seconds"] for row in outcomes),
                3,
            ),
            "semantic_review": "pending",
        },
    )


def run_factual_correctness_calibration(
    capture_path,
    manifest_path,
    extraction_path,
):

    asyncio.run(
        calibrate_factual_correctness(
            capture_path,
            manifest_path,
            extraction_path,
        )
    )
