"""Experimental bidirectional factual correctness scoring."""

from .reference_claim_recall import (
    validate_reference_claims,
)

from .reference_recall_integrated import (
    evaluate_claims_with_retry,
    validate_manifest_identity,
)

from .reviewed_reference_claims import (
    resolve_reviewed_claims,
)

from .reference_recall_retry import RETRY_PROFILE


FACTUAL_CORRECTNESS_PROFILE = (
    "answer-factual-correctness-bidirectional-v1"
)


def calculate_f1(precision, recall):

    for value in (precision, recall):

        if (
            type(value) not in (int, float)
            or not 0.0 <= value <= 1.0
        ):
            raise ValueError("Invalid scoring component.")

    if precision + recall == 0:
        return 0.0

    return (
        2 * precision * recall
        / (precision + recall)
    )


def validate_extraction(extraction):

    if not isinstance(extraction, dict):
        raise ValueError("Invalid extraction result.")

    status = extraction.get("status")

    if status not in (
        "candidate_ready",
        "review_required",
        "no_claims",
        "not_applicable",
    ):
        raise ValueError("Unsuccessful extraction.")

    claims = extraction.get("answer_claims")

    if not isinstance(claims, list):
        raise ValueError("Invalid answer claim list.")

    if any(
        not isinstance(claim, str)
        or not claim.strip()
        for claim in claims
    ):
        raise ValueError("Invalid answer claim.")

    count = extraction.get("claim_count")

    if type(count) is not int or count != len(claims):
        raise ValueError("Claim count mismatch.")

    review = extraction.get("review_required")

    if type(review) is not bool:
        raise ValueError("Invalid review indicator.")

    if review != (status == "review_required"):
        raise ValueError("Review status mismatch.")

    if status == "candidate_ready" and not claims:
        raise ValueError("Missing candidate claims.")

    if status in (
        "no_claims",
        "not_applicable",
    ) and claims:
        raise ValueError("Unexpected answer claims.")

    return claims


async def evaluate_factual_correctness(
    *,
    llm,
    extraction,
    reference_claims,
    answerable,
    confirmed_refusal=False,
):

    if type(answerable) is not bool:
        raise ValueError("Invalid answerability flag.")

    if type(confirmed_refusal) is not bool:
        raise ValueError("Invalid refusal flag.")

    claims = validate_extraction(extraction)

    if not isinstance(reference_claims, (list, tuple)):
        raise ValueError("Invalid reference claim list.")

    references = list(reference_claims)

    if answerable:
        references = list(
            validate_reference_claims(references)
        )
    elif references:
        raise ValueError(
            "Unanswerable reference contains claims."
        )

    status = extraction["status"]

    if confirmed_refusal and (
        claims or status != "no_claims"
    ):
        raise ValueError(
            "Confirmed refusal conflicts with extraction."
        )

    result = {
        "profile": FACTUAL_CORRECTNESS_PROFILE,
        "retry_profile": RETRY_PROFILE,
        "extraction_profile": extraction.get("profile"),
        "extraction_status": status,
        "review_required": extraction["review_required"],
        "score_provisional": False,
        "confirmed_refusal": confirmed_refusal,
        "status": "not_applicable",
        "score": None,
        "precision": None,
        "recall": None,
        "answer_claim_count": len(claims),
        "reference_claim_count": len(references),
        "supported_answer_claims": None,
        "covered_reference_claims": None,
        "precision_classifications": [],
        "recall_classifications": [],
        "logical_calls": 0,
        "total_attempts": 0,
        "recovered_claims": 0,
        "validation_failure_count": 0,
        "reason": None,
    }

    if not answerable:

        result["reason"] = "Unanswerable reference."

        return result

    if status == "not_applicable":

        result["reason"] = "No generated response."

        return result

    if not claims:

        if confirmed_refusal:

            result.update({
                "status": "success",
                "score": 0.0,
                "precision": 0.0,
                "recall": 0.0,
                "supported_answer_claims": 0,
                "covered_reference_claims": 0,
                "reason": "Confirmed answerable refusal.",
            })

        else:

            result.update({
                "status": "undefined",
                "review_required": True,
                "reason": "Empty extraction requires review.",
            })

        return result

    claims = list(validate_reference_claims(claims))

    precision_result = await evaluate_claims_with_retry(
        llm=llm,
        claims=claims,
        retrieved_contexts=references,
    )

    recall_result = await evaluate_claims_with_retry(
        llm=llm,
        claims=references,
        retrieved_contexts=claims,
    )

    def validate_direction(direction, expected):

        if direction["reference_claim_count"] != len(expected):
            raise ValueError("Verification denominator changed.")

        classifications = direction["classifications"]

        if [
            row["statement"] for row in classifications
        ] != expected:
            raise ValueError("Verification identity changed.")

        verdicts = [
            row["verdict"] for row in classifications
        ]

        if any(
            type(value) is not int or value not in (0, 1)
            for value in verdicts
        ):
            raise ValueError("Invalid binary verdict.")

        supported = sum(verdicts)

        if supported != direction["supported_claims"]:
            raise ValueError("Supported count mismatch.")

        score = supported / len(expected)

        if direction["score"] != score:
            raise ValueError("Directional score mismatch.")

        return supported, score

    supported, precision = validate_direction(
        precision_result,
        claims,
    )

    covered, recall = validate_direction(
        recall_result,
        references,
    )

    result.update({
        "status": "success",
        "score": calculate_f1(precision, recall),
        "precision": precision,
        "recall": recall,
        "score_provisional": extraction["review_required"],
        "supported_answer_claims": supported,
        "covered_reference_claims": covered,
        "precision_classifications": (
            precision_result["classifications"]
        ),
        "recall_classifications": (
            recall_result["classifications"]
        ),
    })

    for key in (
        "logical_calls",
        "total_attempts",
        "recovered_claims",
        "validation_failure_count",
    ):

        result[key] = (
            precision_result[key]
            + recall_result[key]
        )

    return result


async def evaluate_reviewed_factual_correctness(
    *,
    llm,
    manifest,
    record,
    extraction,
    confirmed_refusal=False,
):

    manifest_hash = validate_manifest_identity(manifest)

    references = resolve_reviewed_claims(
        manifest,
        case_id=record["case_id"],
        reference=record["reference"],
        answerable=record["answerable"],
    )

    result = await evaluate_factual_correctness(
        llm=llm,
        extraction=extraction,
        reference_claims=references,
        answerable=record["answerable"],
        confirmed_refusal=confirmed_refusal,
    )

    return {
        **result,
        "case_id": record["case_id"],
        "manifest_sha256": manifest_hash,
        "reference_claim_origin": "manual-reviewed-v1",
    }
