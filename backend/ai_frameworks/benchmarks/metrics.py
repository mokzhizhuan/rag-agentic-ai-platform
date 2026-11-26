
import re
from statistics import mean


def milliseconds(seconds):
    """Convert elapsed seconds to milliseconds."""

    return round(seconds * 1000, 2)


def calculate_source_metrics(passages, answer):
    """Calculate measurable retrieval and citation statistics."""

    similarities = [
        float(p["similarity"])
        for p in passages
        if p.get("similarity") is not None
    ]

    references = {
        int(value)
        for value in re.findall(r"\[(\d+)\]", answer)
    }

    valid_references = {
        number
        for number in references
        if 1 <= number <= len(passages)
    }

    invalid_references = (
        references - valid_references
    )

    return {
        "retrieved_chunks": len(passages),

        "average_similarity": (
            round(mean(similarities), 4)
            if similarities else None
        ),

        "highest_similarity": (
            round(max(similarities), 4)
            if similarities else None
        ),

        "answer_characters": len(answer),

        "valid_citations": len(valid_references),

        "invalid_citations": len(invalid_references),
    }
