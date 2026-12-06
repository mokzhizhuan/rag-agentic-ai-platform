"""Experimental consolidated extraction post-processing."""

from dataclasses import dataclass

from .extraction_normalization import (
    NormalizationResult,
    normalize_extracted_claims,
)

from .extraction_integrity import (
    IntegrityResult,
)

from .extraction_integrity_v2 import (
    inspect_extraction_v2,
)

from .extraction_conditional import (
    ConditionalResult,
    build_conditional_candidate,
)


EXTRACTION_PIPELINE_PROFILE = (
    "hybrid-extraction-v2-experimental"
)


@dataclass(frozen=True)
class ExtractionPipelineResult:

    raw_claims: tuple[str, ...]

    normalization: NormalizationResult

    integrity: IntegrityResult

    conditional: ConditionalResult

    candidate_integrity: IntegrityResult

    profile: str = EXTRACTION_PIPELINE_PROFILE

    @property
    def normalized_claims(self):

        return self.normalization.claims

    @property
    def review_required(self):

        return (
            self.integrity.review_required
            or self.conditional.status == "manual_review"
            or self.conditional.status == "candidate_available"
        )

    @property
    def candidate_available(self):

        return (
            self.conditional.status == "candidate_available"
        )


def process_extracted_claims(response, claims):

    if not isinstance(response, str):
        raise TypeError("Response must be a string.")

    normalization = normalize_extracted_claims(
        claims
    )

    raw_claims = tuple(claims)

    normalized = normalization.claims

    integrity = inspect_extraction_v2(
        response,
        normalized,
    )

    conditional = build_conditional_candidate(
        response,
        normalized,
    )

    candidate_integrity = inspect_extraction_v2(
        response,
        conditional.candidate_claims,
    )

    # Candidates are returned separately.
    # Never silently replace the normalized claims.

    return ExtractionPipelineResult(
        raw_claims=raw_claims,
        normalization=normalization,
        integrity=integrity,
        conditional=conditional,
        candidate_integrity=candidate_integrity,
    )
