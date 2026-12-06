"""Conservative preprocessing for experimental claim extraction."""

from dataclasses import dataclass


PREPROCESSING_PROFILE = "refusal-prefix-v1"


# Only complete, explicitly recognized conversational sentences.
# Do not match arbitrary negative or uncertain statements.

REFUSAL_PREFIXES = (
    "I could not find enough information in your uploaded documents to answer that.",
    "I could not find enough information to answer that.",
    "I cannot fully answer that.",
)


@dataclass(frozen=True)
class PreprocessingResult:

    text: str

    changed: bool

    removed_prefix: str | None

    profile: str = PREPROCESSING_PROFILE


def preprocess_extraction_input(response):

    if not isinstance(response, str):
        raise TypeError("Response must be a string.")

    original = response

    candidate = response.lstrip()

    for prefix in REFUSAL_PREFIXES:

        if not candidate.startswith(prefix):
            continue

        remainder = candidate[len(prefix):]

        # Require whitespace after the complete sentence.
        # Do not remove embedded or joined text.

        if not remainder or not remainder[0].isspace():
            continue

        remainder = remainder.lstrip()

        # Preserve pure refusals unchanged.

        if not remainder.strip():
            continue

        return PreprocessingResult(
            text=remainder,
            changed=True,
            removed_prefix=prefix,
        )

    return PreprocessingResult(
        text=original,
        changed=False,
        removed_prefix=None,
    )
