"""Experimental hybrid extraction for generated answers."""

from dataclasses import asdict

from .answer_metrics import (
    build_answer_metrics,
)

from .evaluation_prompts_v5 import (
    configure_claim_decomposition_v5,
)

from .extraction_preprocessing import (
    preprocess_extraction_input,
)

from .extraction_pipeline import (
    process_extracted_claims,
)

from .guarded_metrics import (
    EvaluationValidationError,
)


ANSWER_EXTRACTION_PROFILE = (
    "answer-extraction-hybrid-v1"
)


def build_answer_decomposer(judge):

    metrics = build_answer_metrics(
        judge,
        profile="local-unified-id-v2",
    )

    correctness = metrics["factual_correctness"]

    configure_claim_decomposition_v5(
        correctness
    )

    return correctness


async def extract_answer_claims(
    *,
    decomposer,
    response,
):

    if not isinstance(response, str):

        raise TypeError(
            "Response must be a string."
        )

    if not response.strip():

        return {
            "profile": ANSWER_EXTRACTION_PROFILE,
            "status": "not_applicable",
            "raw_claims": [],
            "answer_claims": [],
            "claim_count": 0,
            "logical_calls": 0,
            "review_required": False,
            "diagnostics": None,
        }

    prepared = preprocess_extraction_input(
        response
    )

    raw_claims = await decomposer._decompose_claims(
        prepared.text
    )

    if not isinstance(raw_claims, list):

        raise EvaluationValidationError(
            "Invalid extracted claim list."
        )

    if any(
        not isinstance(claim, str)
        or not claim.strip()
        for claim in raw_claims
    ):

        raise EvaluationValidationError(
            "Invalid extracted answer claim."
        )

    pipeline = process_extracted_claims(
        response,
        raw_claims,
    )

    claims = [
        claim.strip()
        for claim in pipeline.normalized_claims
    ]

    review_required = pipeline.review_required

    if review_required:

        status = "review_required"

    elif not claims:

        status = "no_claims"

    else:

        status = "candidate_ready"

    return {
        "profile": ANSWER_EXTRACTION_PROFILE,
        "status": status,
        "raw_claims": list(raw_claims),
        "answer_claims": claims,
        "claim_count": len(claims),
        "logical_calls": 1,
        "review_required": review_required,
        "diagnostics": {
            "preprocessing": asdict(prepared),
            "pipeline": asdict(pipeline),
        },
    }
