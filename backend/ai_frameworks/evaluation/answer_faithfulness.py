"""Experimental answer faithfulness with single-claim verification."""

from .reference_recall_integrated import (
    evaluate_claims_with_retry,
)

from .reference_claim_recall import (
    validate_contexts,
)

from .reference_recall_retry import (
    RETRY_PROFILE,
)


FAITHFULNESS_PROFILE = (
    "answer-faithfulness-single-retry-v1"
)


async def evaluate_answer_faithfulness(
    *,
    llm,
    extraction,
    retrieved_contexts,
    answerable,
):

    if type(answerable) is not bool:
        raise ValueError("Invalid answerability flag.")

    if not isinstance(extraction, dict):
        raise ValueError("Invalid extraction result.")

    extraction_status = extraction.get("status")

    if extraction_status not in (
        "candidate_ready",
        "review_required",
        "no_claims",
        "not_applicable",
    ):
        raise ValueError("Unsuccessful answer extraction.")

    claims = extraction.get("answer_claims")

    if not isinstance(claims, list):
        raise ValueError("Invalid answer claim list.")

    if any(
        not isinstance(claim, str)
        or not claim.strip()
        for claim in claims
    ):
        raise ValueError("Invalid answer claim.")

    if type(extraction.get("claim_count")) is not int:
        raise ValueError("Invalid claim count.")

    if extraction["claim_count"] != len(claims):
        raise ValueError("Answer claim count mismatch.")

    if type(extraction.get("review_required")) is not bool:
        raise ValueError("Invalid review indicator.")

    if extraction_status in (
        "no_claims",
        "not_applicable",
    ) and claims:
        raise ValueError("Unexpected answer claims.")

    if extraction_status == "candidate_ready" and not claims:
        raise ValueError("Candidate claims missing.")

    if extraction["review_required"] != (
        extraction_status == "review_required"
    ):
        raise ValueError("Extraction review status mismatch.")

    contexts = validate_contexts(
        retrieved_contexts
    )

    result = {
        "profile": FAITHFULNESS_PROFILE,
        "extraction_profile": extraction.get("profile"),
        "extraction_status": extraction_status,
        "retry_profile": RETRY_PROFILE,
        "review_required": extraction["review_required"],
        "answer_claim_count": len(claims),
        "supported_claims": None,
        "unsupported_claims": None,
        "status": "not_applicable",
        "score": None,
        "score_provisional": False,
        "reason": None,
        "logical_calls": 0,
        "total_attempts": 0,
        "recovered_claims": 0,
        "validation_failure_count": 0,
        "classifications": [],
    }

    if not answerable:

        result["reason"] = (
            "Unanswerable reference case."
        )

        return result

    if extraction_status == "not_applicable":

        result["reason"] = (
            "No generated response available."
        )

        return result

    if not contexts:

        result["reason"] = (
            "No retrieved evidence available."
        )

        return result

    if not claims:

        result["status"] = "undefined"

        result["reason"] = (
            "No factual answer claims available."
        )

        return result

    verified = await evaluate_claims_with_retry(
        llm=llm,
        claims=claims,
        retrieved_contexts=contexts,
    )

    denominator = verified["reference_claim_count"]

    if denominator != len(claims):
        raise ValueError("Answer denominator changed.")

    classifications = verified["classifications"]

    if [
        item["statement"]
        for item in classifications
    ] != claims:
        raise ValueError("Answer claim identity changed.")

    numerator = verified["supported_claims"]

    result.update({
        "status": "success",
        "score": numerator / denominator,
        "score_provisional": extraction["review_required"],
        "supported_claims": numerator,
        "unsupported_claims": denominator - numerator,
        "logical_calls": verified["logical_calls"],
        "total_attempts": verified["total_attempts"],
        "recovered_claims": verified["recovered_claims"],
        "validation_failure_count": (
            verified["validation_failure_count"]
        ),
        "classifications": classifications,
    })

    return result
