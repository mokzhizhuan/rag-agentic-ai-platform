"""Experimental reference-only claim extraction."""

from dataclasses import asdict

from .answer_metrics import build_answer_metrics

from .evaluation_prompts_v5 import (
    configure_claim_decomposition_v5,
)

from .extraction_preprocessing import (
    preprocess_extraction_input,
)

from .extraction_pipeline import (
    process_extracted_claims,
)

from .reference_claim_recall import (
    validate_reference_claims,
    RecallValidationError,
)


REFERENCE_EXTRACTION_PROFILE = (
    "reference-extraction-hybrid-v1"
)


def build_reference_decomposer(judge):

    metrics = build_answer_metrics(
        judge,
        profile="local-unified-id-v2",
    )

    correctness = metrics["factual_correctness"]

    configure_claim_decomposition_v5(correctness)

    return correctness


async def extract_reference_claims(
    *,
    decomposer,
    reference,
    answerable,
):

    if type(answerable) is not bool:
        raise TypeError("Invalid answerability flag.")

    if not isinstance(reference, str):
        raise TypeError("Reference must be a string.")

    if not reference.strip():
        raise RecallValidationError("Blank reference.")

    if not answerable:

        return {
            "profile": REFERENCE_EXTRACTION_PROFILE,
            "status": "not_applicable",
            "reference_claims": [],
            "raw_claims": [],
            "logical_calls": 0,
            "review_required": False,
            "diagnostics": None,
        }

    prepared = preprocess_extraction_input(
        reference
    )

    # Only the reference is supplied.
    # No question, generated answer, expected labels
    # or retrieved evidence is passed to the judge.

    raw = await decomposer._decompose_claims(
        prepared.text
    )

    if not isinstance(raw, list):
        raise RecallValidationError(
            "Invalid extracted claim container."
        )

    pipeline = process_extracted_claims(
        reference,
        raw,
    )

    claims = validate_reference_claims(
        pipeline.normalized_claims
    )

    review_required = (
        pipeline.review_required
        or prepared.changed
        or bool(pipeline.normalization.removed_metadata)
    )

    return {
        "profile": REFERENCE_EXTRACTION_PROFILE,
        "status": (
            "review_required"
            if review_required
            else "candidate_ready"
        ),
        "reference_claims": list(claims),
        "raw_claims": list(raw),
        "logical_calls": 1,
        "review_required": review_required,
        "diagnostics": {
            "preprocessing": asdict(prepared),
            "pipeline": asdict(pipeline),
        },
    }
