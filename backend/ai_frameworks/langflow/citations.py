
import re


CITATION_PATTERN = re.compile(r"\[(\d+)\]")


def validate_citations(
    answer: str,
    sources: list[dict],
) -> dict:
    """Check whether citation numbers refer to supplied sources."""

    if not isinstance(answer, str):
        raise ValueError("Answer must be text.")

    allowed = {
        source["citation"]
        for source in sources
    }

    cited = sorted({
        int(match)
        for match in CITATION_PATTERN.findall(answer)
    })

    valid = [
        number
        for number in cited
        if number in allowed
    ]

    invalid = [
        number
        for number in cited
        if number not in allowed
    ]

    return {
        "has_citations": bool(cited),
        "cited_indices": cited,
        "valid_indices": valid,
        "invalid_indices": invalid,
        "all_citations_valid": (
            bool(cited) and not invalid
        ),
    }
