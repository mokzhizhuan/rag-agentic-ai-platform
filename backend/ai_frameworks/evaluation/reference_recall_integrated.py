"""Experimental approved-reference recall with bounded retry."""

from .reviewed_reference_claims import (
    fingerprint,
    resolve_reviewed_claims,
    MANIFEST_PROFILE,
)

from .reference_claim_recall import (
    validate_reference_claims,
    validate_contexts,
    validate_single_verdict,
    RecallValidationError,
)

from .reference_recall_retry import (
    verify_reference_claim_with_retry,
    RETRY_PROFILE,
)


INTEGRATED_RECALL_PROFILE = (
    "reviewed-reference-recall-retry-v1"
)

APPROVED_MANIFEST_SHA256 = (
    "b0c9a1a05693cfd7890e25bee269d58090"
    "ba102245143157ba15c0b84f6374d1"
)


def validate_manifest_identity(manifest):

    if not isinstance(manifest, dict):
        raise ValueError("Invalid reference manifest.")

    if manifest.get("profile") != MANIFEST_PROFILE:
        raise ValueError("Invalid manifest profile.")

    payload = {
        key: value
        for key, value in manifest.items()
        if key != "manifest_sha256"
    }

    actual = fingerprint(payload)

    if (
        actual != APPROVED_MANIFEST_SHA256
        or manifest.get("manifest_sha256") != actual
    ):
        raise ValueError("Approved manifest identity mismatch.")

    return actual


async def evaluate_claims_with_retry(
    *,
    llm,
    claims,
    retrieved_contexts,
):

    claims = validate_reference_claims(claims)

    contexts = validate_contexts(
        retrieved_contexts
    )

    evidence = "\n".join(contexts)

    classifications = []

    logical_calls = 0
    total_attempts = 0
    recovered_claims = 0
    validation_failures = 0

    for index, claim in enumerate(claims, start=1):

        if not contexts:

            result = {
                "statement": claim,
                "verdict": 0,
                "reason": "No retrieved evidence.",
                "retry_profile": RETRY_PROFILE,
                "attempt_count": 0,
                "validation_failures": [],
                "recovered": False,
            }

        else:

            logical_calls += 1

            result = await verify_reference_claim_with_retry(
                llm=llm,
                claim=claim,
                evidence=evidence,
            )

            validate_single_verdict(
                claim,
                [result],
            )

            attempts = result.get("attempt_count")
            failures = result.get("validation_failures")
            recovered = result.get("recovered")

            if (
                type(attempts) is not int
                or attempts not in (1, 2)
            ):
                raise RecallValidationError(
                    "Invalid verification attempt count."
                )

            if (
                not isinstance(failures, list)
                or len(failures) != attempts - 1
                or any(
                    not isinstance(item, str)
                    or not item.strip()
                    for item in failures
                )
            ):
                raise RecallValidationError(
                    "Invalid failure metadata."
                )

            if recovered is not (attempts > 1):
                raise RecallValidationError(
                    "Invalid recovery indicator."
                )

            if result.get("retry_profile") != RETRY_PROFILE:
                raise RecallValidationError(
                    "Invalid retry profile."
                )

            total_attempts += attempts

            recovered_claims += int(recovered)

            validation_failures += len(failures)

        classifications.append({
            "claim_id": f"C{index:03d}",
            "statement": result["statement"],
            "verdict": result["verdict"],
            "reason": result["reason"],
            "attempt_count": result["attempt_count"],
            "validation_failures": result["validation_failures"],
            "recovered": result["recovered"],
        })

    denominator = len(claims)

    numerator = sum(
        row["verdict"]
        for row in classifications
    )

    if len(classifications) != denominator:
        raise RecallValidationError(
            "Incomplete reference verification."
        )

    return {
        "profile": INTEGRATED_RECALL_PROFILE,
        "retry_profile": RETRY_PROFILE,
        "status": "success",
        "score": numerator / denominator,
        "supported_claims": numerator,
        "reference_claim_count": denominator,
        "logical_calls": logical_calls,
        "total_attempts": total_attempts,
        "recovered_claims": recovered_claims,
        "validation_failure_count": validation_failures,
        "classifications": classifications,
    }


async def evaluate_reviewed_recall(
    *,
    llm,
    manifest,
    record,
):

    manifest_hash = validate_manifest_identity(
        manifest
    )

    if type(record.get("answerable")) is not bool:
        raise ValueError("Invalid answerability flag.")

    claims = resolve_reviewed_claims(
        manifest,
        case_id=record["case_id"],
        reference=record["reference"],
        answerable=record["answerable"],
    )

    metadata = {
        "case_id": record["case_id"],
        "manifest_profile": MANIFEST_PROFILE,
        "manifest_sha256": manifest_hash,
        "claim_origin": "manual-reviewed-v1",
    }

    if not record["answerable"]:

        if claims:
            raise ValueError(
                "Unanswerable reference contains claims."
            )

        return {
            **metadata,
            "profile": INTEGRATED_RECALL_PROFILE,
            "retry_profile": RETRY_PROFILE,
            "status": "not_applicable",
            "score": None,
            "supported_claims": 0,
            "reference_claim_count": 0,
            "logical_calls": 0,
            "total_attempts": 0,
            "recovered_claims": 0,
            "validation_failure_count": 0,
            "classifications": [],
        }

    result = await evaluate_claims_with_retry(
        llm=llm,
        claims=claims,
        retrieved_contexts=record["retrieved_contexts"],
    )

    return {
        **metadata,
        **result,
    }
