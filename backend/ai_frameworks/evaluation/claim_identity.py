
from .guarded_metrics import (
    EvaluationValidationError,
)


def build_claim_map(claims):

    if not isinstance(claims, list):
        raise EvaluationValidationError(
            "Invalid claim list."
        )

    claim_map = {}

    for index, claim in enumerate(
        claims,
        start=1,
    ):

        if (
            not isinstance(claim, str)
            or not claim.strip()
        ):
            raise EvaluationValidationError(
                "Invalid claim text."
            )

        claim_id = f"C{index:03d}"

        claim_map[claim_id] = claim

    return claim_map


def validate_claim_verdicts(
    claim_map,
    verdicts,
):

    if not isinstance(verdicts, list):
        raise EvaluationValidationError(
            "Invalid verdict list."
        )

    if len(verdicts) != len(claim_map):
        raise EvaluationValidationError(
            "Claim verdict count mismatch."
        )

    validated = {}

    for item in verdicts:

        if not isinstance(item, dict):
            raise EvaluationValidationError(
                "Invalid verdict object."
            )

        claim_id = item.get("claim_id")
        verdict = item.get("verdict")
        reason = item.get("reason")

        if not isinstance(claim_id, str):
            raise EvaluationValidationError(
                "Invalid claim ID type."
            )

        if claim_id not in claim_map:
            raise EvaluationValidationError(
                "Unknown claim ID."
            )

        if claim_id in validated:
            raise EvaluationValidationError(
                "Duplicate claim ID."
            )

        if (
            type(verdict) is not int
            or verdict not in (0, 1)
        ):
            raise EvaluationValidationError(
                "Invalid verdict value."
            )

        if (
            not isinstance(reason, str)
            or not reason.strip()
        ):
            raise EvaluationValidationError(
                "Invalid verdict explanation."
            )

        validated[claim_id] = {
            "statement": claim_map[claim_id],
            "verdict": verdict,
            "reason": reason,
        }

    if set(validated) != set(claim_map):
        raise EvaluationValidationError(
            "Missing claim IDs."
        )

    return [
        validated[claim_id]
        for claim_id in claim_map
    ]
