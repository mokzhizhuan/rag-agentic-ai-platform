"""Deterministic evidence identity for experimental verification."""

import re

from .guarded_metrics import EvaluationValidationError


EVIDENCE_PROFILE = "evidence-paragraph-id-v1"


def build_evidence_map(evidence):

    if not isinstance(evidence, str):
        raise TypeError("Evidence must be a string.")

    # Split on paragraph boundaries rather than
    # individual sentences.
    #
    # Preserve internal line breaks, conditions,
    # lists and related statements.

    paragraphs = re.split(
        r"\r?\n[ \t]*\r?\n",
        evidence,
    )

    evidence_map = {}

    for paragraph in paragraphs:

        text = paragraph.strip()

        if not text:
            continue

        evidence_id = (
            f"E{len(evidence_map) + 1:03d}"
        )

        evidence_map[evidence_id] = text

    return evidence_map


def resolve_evidence_ids(
    evidence_map,
    evidence_ids,
    require_evidence=False,
):

    if not isinstance(evidence_map, dict):
        raise TypeError("Evidence map must be a dictionary.")

    if not isinstance(evidence_ids, list):
        raise EvaluationValidationError(
            "Invalid evidence ID list."
        )

    if require_evidence and not evidence_ids:
        raise EvaluationValidationError(
            "Required evidence IDs missing."
        )

    if len(evidence_ids) > 4:
        raise EvaluationValidationError(
            "Too many evidence IDs."
        )

    resolved = []

    seen = set()

    for evidence_id in evidence_ids:

        if not isinstance(evidence_id, str):
            raise EvaluationValidationError(
                "Invalid evidence ID type."
            )

        if evidence_id not in evidence_map:
            raise EvaluationValidationError(
                "Unknown evidence ID."
            )

        if evidence_id in seen:
            raise EvaluationValidationError(
                "Duplicate evidence ID."
            )

        text = evidence_map[evidence_id]

        if not isinstance(text, str) or not text.strip():
            raise EvaluationValidationError(
                "Invalid evidence passage."
            )

        seen.add(evidence_id)

        resolved.append(text)

    return resolved
