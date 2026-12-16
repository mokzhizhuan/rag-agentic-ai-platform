"""Refined diagnostics preserving the original V1 implementation."""

import re

from .extraction_integrity import (
    IntegrityResult,
    inspect_extraction as inspect_v1,
)


INTEGRITY_PROFILE = "extraction-integrity-v2"


TRAILING_SECTION_ATTRIBUTION = re.compile(
    r",\s+as\s+stated\s+in\s+section\s+\d+"
    r"(?:\s+of\s+the\s+provided\s+source\s+passages)?"
    r"\."
    r"(?=\s*(?:\[\d+\](?:\s*,\s*\[\d+\])*)?\s*$)",
    re.IGNORECASE,
)


def prepare_attribution_text(text):

    if not isinstance(text, str):
        raise TypeError("Text must be a string.")

    return TRAILING_SECTION_ATTRIBUTION.sub(
        ".",
        text,
    )


def inspect_extraction_v2(response, claims):

    if not isinstance(response, str):
        raise TypeError("Response must be a string.")

    if not isinstance(claims, (list, tuple)):
        raise TypeError("Claims must be a list or tuple.")

    if any(
        not isinstance(claim, str)
        for claim in claims
    ):
        raise TypeError("Each claim must be a string.")

    prepared_response = prepare_attribution_text(
        response
    )

    prepared_claims = [
        prepare_attribution_text(claim)
        for claim in claims
    ]

    original_result = inspect_v1(
        prepared_response,
        prepared_claims,
    )

    return IntegrityResult(
        issues=original_result.issues,
        profile=INTEGRITY_PROFILE,
    )
