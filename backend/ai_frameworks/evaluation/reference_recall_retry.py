"""Experimental bounded retry for reference claim verification."""

from pydantic import ValidationError

from instructor.core.exceptions import (
    IncompleteOutputException,
)

from .guarded_metrics import EvaluationValidationError

from .id_verification import verify_claims_by_id

from .reference_claim_recall import (
    RecallValidationError,
    validate_single_verdict,
    validate_reference_claims,
)


RETRY_PROFILE = "reference-recall-structural-retry-v1"

MAX_ATTEMPTS = 2

RETRYABLE_ERRORS = (
    EvaluationValidationError,
    RecallValidationError,
    ValidationError,
    IncompleteOutputException,
)


async def verify_reference_claim_with_retry(
    *,
    llm,
    claim,
    evidence,
):

    claim = validate_reference_claims(
        [claim]
    )[0]

    if not isinstance(evidence, str):
        raise TypeError("Evidence must be a string.")

    if not evidence.strip():
        raise ValueError("Evidence must not be blank.")

    failures = []

    for attempt in range(1, MAX_ATTEMPTS + 1):

        try:

            raw = await verify_claims_by_id(
                llm=llm,
                claims=[claim],
                evidence=evidence,
                enforce_count=True,
            )

            validated = validate_single_verdict(
                claim,
                raw,
            )

            return {
                **validated,
                "retry_profile": RETRY_PROFILE,
                "attempt_count": attempt,
                "validation_failures": list(failures),
                "recovered": attempt > 1,
            }

        except RETRYABLE_ERRORS as exc:

            failures.append(
                type(exc).__name__
            )

            if attempt == MAX_ATTEMPTS:
                raise

    raise RuntimeError("Unreachable retry state.")
