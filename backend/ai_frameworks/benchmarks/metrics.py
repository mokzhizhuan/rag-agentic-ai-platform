
import re

from statistics import mean


CITATION_PATTERN = re.compile(
    r"\[(\d+)\]"
)


def milliseconds(seconds):
    """Convert elapsed seconds to milliseconds."""

    return round(seconds * 1000, 2)


def calculate_citation_metrics(
    answer,
    source_count,
):
    """Measure numeric citation presence and validity."""

    if not isinstance(answer, str):

        raise ValueError(
            "Answer must be a string."
        )

    if (
        type(source_count) is not int
        or source_count < 0
    ):

        raise ValueError(
            "Invalid source count."
        )

    # Preserve every citation occurrence.

    citation_indices = [
        int(value)
        for value in CITATION_PATTERN.findall(
            answer
        )
    ]

    # Preserve unique citation indices.

    unique_references = set(
        citation_indices
    )

    valid_references = {
        number
        for number in unique_references
        if 1 <= number <= source_count
    }

    invalid_references = (
        unique_references - valid_references
    )

    valid_occurrences = [
        number
        for number in citation_indices
        if number in valid_references
    ]

    invalid_occurrences = [
        number
        for number in citation_indices
        if number in invalid_references
    ]

    citation_count = len(
        citation_indices
    )

    return {

        "citation_present": (
            citation_count > 0
        ),

        "citation_count": citation_count,

        "citation_indices": citation_indices,

        "unique_citation_count": len(
            unique_references
        ),

        # Existing backward-compatible fields.

        "valid_citations": len(
            valid_references
        ),

        "invalid_citations": len(
            invalid_references
        ),

        "valid_citation_indices": sorted(
            valid_references
        ),

        "invalid_citation_indices": sorted(
            invalid_references
        ),

        "valid_citation_occurrences": len(
            valid_occurrences
        ),

        "invalid_citation_occurrences": len(
            invalid_occurrences
        ),

        "citation_validity_rate": (
            len(valid_occurrences)
            / citation_count
            if citation_count
            else None
        ),

        "citation_indices_valid": (
            not bool(invalid_references)
            if citation_count
            else None
        ),

        "cited_source_coverage": (
            len(valid_references)
            / source_count
            if source_count
            else None
        ),
    }


def calculate_source_metrics(
    passages,
    answer,
):
    """Calculate retrieval and citation statistics."""

    similarities = [
        float(p["similarity"])
        for p in passages
        if p.get("similarity") is not None
    ]

    metrics = {

        "retrieved_chunks": len(passages),

        "average_similarity": (
            round(mean(similarities), 4)
            if similarities
            else None
        ),

        "highest_similarity": (
            round(max(similarities), 4)
            if similarities
            else None
        ),

        "answer_characters": len(answer),
    }

    metrics.update(
        calculate_citation_metrics(
            answer=answer,
            source_count=len(passages),
        )
    )

    return metrics
