"""Experimental recall with a fixed reference claim denominator."""

from .id_verification import verify_claims_by_id


RECALL_PROFILE = "reference-claim-single-v1"


class RecallValidationError(ValueError):
    """Invalid reference claims or verification output."""


def reference_claim_identity(claim):

    """Preserve explicitly quoted literals during comparison."""

    import re

    parts = re.split(r'("(?:\\.|[^"\\])*"|`[^`]*`)', claim)

    return tuple(
        part if index % 2 else
        " ".join(part.split()).casefold()
        for index, part in enumerate(parts)
    )


def validate_reference_claims(claims):

    if not isinstance(claims, (list, tuple)):
        raise RecallValidationError("Expected reference claim sequence.")

    if not 1 <= len(claims) <= 32:
        raise RecallValidationError("Invalid reference claim count.")

    normalized = []

    seen = set()

    for claim in claims:

        if not isinstance(claim, str):
            raise RecallValidationError("Claim must be a string.")

        claim = claim.strip()

        if not claim or len(claim) > 2000:
            raise RecallValidationError("Invalid claim length.")

        identity = reference_claim_identity(claim)

        if identity in seen:
            raise RecallValidationError("Duplicate reference claim.")

        seen.add(identity)

        normalized.append(claim)

    return tuple(normalized)


def validate_contexts(contexts):

    if not isinstance(contexts, (list, tuple)):
        raise RecallValidationError("Invalid context sequence.")

    result = []

    for context in contexts:

        if not isinstance(context, str):
            raise RecallValidationError("Context must be a string.")

        if not context.strip():
            raise RecallValidationError("Blank context.")

        result.append(context)

    return tuple(result)


def validate_single_verdict(claim, results):

    if not isinstance(results, list) or len(results) != 1:
        raise RecallValidationError("Expected exactly one verdict.")

    result = results[0]

    if not isinstance(result, dict):
        raise RecallValidationError("Invalid verdict object.")

    if result.get("statement") != claim:
        raise RecallValidationError("Reference claim identity mismatch.")

    verdict = result.get("verdict")

    if type(verdict) is not int or verdict not in (0, 1):
        raise RecallValidationError("Invalid binary verdict.")

    reason = result.get("reason")

    if not isinstance(reason, str) or not reason.strip():
        raise RecallValidationError("Missing verification reason.")

    return {
        "statement": claim,
        "verdict": verdict,
        "reason": reason,
    }


async def evaluate_reference_claims(
    *,
    llm,
    claims,
    retrieved_contexts,
):

    claims = validate_reference_claims(claims)

    contexts = validate_contexts(retrieved_contexts)

    classifications = []

    logical_calls = 0

    evidence = "\n".join(contexts)

    for index, claim in enumerate(claims, start=1):

        if not contexts:

            result = {
                "statement": claim,
                "verdict": 0,
                "reason": "No retrieved evidence.",
            }

        else:

            logical_calls += 1

            raw = await verify_claims_by_id(
                llm=llm,
                claims=[claim],
                evidence=evidence,
                enforce_count=True,
            )

            result = validate_single_verdict(
                claim,
                raw,
            )

        classifications.append({
            "claim_id": f"C{index:03d}",
            **result,
        })

    numerator = sum(
        row["verdict"]
        for row in classifications
    )

    denominator = len(claims)

    if len(classifications) != denominator:
        raise RecallValidationError("Classification count mismatch.")

    return {
        "profile": RECALL_PROFILE,
        "score": numerator / denominator,
        "supported_claims": numerator,
        "reference_claim_count": denominator,
        "logical_calls": logical_calls,
        "classifications": classifications,
    }

