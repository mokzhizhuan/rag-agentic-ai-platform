"""Conservative normalization for experimental claim extraction."""

import re

from dataclasses import dataclass


NORMALIZATION_PROFILE = "claim-normalization-v1"


_METADATA_PATTERNS = (
    re.compile(
        r"\[\d+\](?:\s*,\s*\[\d+\])*\s*\.?"
    ),
    re.compile(
        r"(?:Reference|Citation)\s+\[\d+\]\s+is cited\.?",
        re.IGNORECASE,
    ),
    re.compile(
        r"Document:\s*[\w.-]+\.(?:txt|pdf|docx|md|csv)\.?",
        re.IGNORECASE,
    ),
)


@dataclass(frozen=True)
class NormalizationResult:

    claims: tuple[str, ...]

    removed_metadata: tuple[str, ...]

    removed_duplicates: tuple[str, ...]

    profile: str = NORMALIZATION_PROFILE

    @property
    def changed(self):

        return bool(
            self.removed_metadata
            or self.removed_duplicates
        )


def is_metadata_only(claim):

    if not isinstance(claim, str):
        raise TypeError("Claim must be a string.")

    text = claim.strip()

    return any(
        pattern.fullmatch(text) is not None
        for pattern in _METADATA_PATTERNS
    )


def normalize_extracted_claims(claims):

    if not isinstance(claims, (list, tuple)):
        raise TypeError("Claims must be a list or tuple.")

    retained = []

    removed_metadata = []

    removed_duplicates = []

    seen = set()

    for claim in claims:

        if not isinstance(claim, str):
            raise TypeError("Claim must be a string.")

        if not claim.strip():
            raise ValueError("Empty factual claim.")

        if is_metadata_only(claim):

            removed_metadata.append(claim)

            continue

        # Compare using trimmed text but preserve
        # the first original substantive claim.

        key = claim.strip()

        if key in seen:

            removed_duplicates.append(claim)

            continue

        seen.add(key)

        retained.append(claim)

    return NormalizationResult(
        claims=tuple(retained),
        removed_metadata=tuple(removed_metadata),
        removed_duplicates=tuple(removed_duplicates),
    )
