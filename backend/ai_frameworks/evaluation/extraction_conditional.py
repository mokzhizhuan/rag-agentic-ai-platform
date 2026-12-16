"""Experimental source-preserving conditional claim candidates."""

import re

from dataclasses import dataclass

from .extraction_integrity_v2 import (
    inspect_extraction_v2,
)


CONDITIONAL_PROFILE = "conditional-preservation-v1"


# Narrow eligibility check, not a general sentence parser.
#
# Accept a single plain sentence ending in a period.
# Reject internal sentence punctuation, quotations,
# citations, lists, and multiline responses.

SINGLE_SENTENCE = re.compile(
    r"""[^\r\n.!?;:"“”\[\]]+\."""
)


@dataclass(frozen=True)
class ConditionalResult:

    original_claims: tuple[str, ...]

    candidate_claims: tuple[str, ...]

    status: str

    reason: str

    profile: str = CONDITIONAL_PROFILE


def build_conditional_candidate(response, claims):

    diagnostics = inspect_extraction_v2(
        response,
        claims,
    )

    original = tuple(claims)

    condition_warning = any(
        issue.code == "potential_condition_scope_change"
        for issue in diagnostics.issues
    )

    if not condition_warning:

        return ConditionalResult(
            original_claims=original,
            candidate_claims=original,
            status="unchanged",
            reason="no_condition_warning",
        )

    text = response.strip()

    if not original:

        return ConditionalResult(
            original_claims=original,
            candidate_claims=original,
            status="manual_review",
            reason="empty_extraction",
        )

    if SINGLE_SENTENCE.fullmatch(text) is None:

        return ConditionalResult(
            original_claims=original,
            candidate_claims=original,
            status="manual_review",
            reason="complex_original_response",
        )

    # Preserve the original sentence verbatim.
    # Do not merge or reconstruct extracted fragments.
    #
    # The returned candidate is experimental and
    # must not automatically replace production claims.

    return ConditionalResult(
        original_claims=original,
        candidate_claims=(text,),
        status="candidate_available",
        reason="verbatim_conditional_sentence",
    )
