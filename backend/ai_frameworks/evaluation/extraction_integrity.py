"""Heuristic extraction diagnostics without automatic claim repair."""

import re

from dataclasses import dataclass


INTEGRITY_PROFILE = "extraction-integrity-v1"


NUMBER_WORDS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
}


NUMBER_PATTERN = re.compile(
    r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?!\d)"
)


WORD_NUMBER_PATTERN = re.compile(
    r"\b(?:"
    + "|".join(NUMBER_WORDS)
    + r")\b",
    re.IGNORECASE,
)


QUALIFIER_PATTERN = re.compile(
    r"\b(?:local|remote|offline|online|"
    r"public|private|internal|external)\b",
    re.IGNORECASE,
)


METHOD_PATTERN = re.compile(
    r"\b(?:using|via)\s+"
    r"([A-Za-z][A-Za-z0-9_-]*"
    r"(?:\s+[A-Za-z0-9_-]+){0,3})"
    r"(?=[.,;!?]|\s*$)",
    re.IGNORECASE,
)


CONDITION_PATTERN = re.compile(
    r"\b(?:only\s+when|only\s+if|"
    r"provided\s+that|unless|subject\s+to|"
    r"contingent\s+upon)\b",
    re.IGNORECASE,
)


ATTRIBUTION_PREFIX = re.compile(
    r"^According to\s+[^,\n]+,\s*",
    re.IGNORECASE,
)


TRAILING_CITATIONS = re.compile(
    r"(?<=\.)\s+"
    r"\[\d+\](?:\s*,\s*\[\d+\])*\s*$"
)


LIST_NUMBER_PATTERN = re.compile(
    r"(?m)^\s*\d+\.\s+"
)


@dataclass(frozen=True)
class IntegrityIssue:

    code: str

    value: str


@dataclass(frozen=True)
class IntegrityResult:

    issues: tuple[IntegrityIssue, ...]

    profile: str = INTEGRITY_PROFILE

    @property
    def review_required(self):

        return bool(self.issues)


def prepare_diagnostic_text(text):

    # This creates a temporary diagnostic representation.
    # It never changes the original response or claim list.

    text = ATTRIBUTION_PREFIX.sub("", text.strip())

    text = TRAILING_CITATIONS.sub("", text)

    text = LIST_NUMBER_PATTERN.sub("", text)

    return text


def extract_numbers(text):

    text = prepare_diagnostic_text(text)

    values = set(NUMBER_PATTERN.findall(text))

    values.update(
        NUMBER_WORDS[word.lower()]
        for word in WORD_NUMBER_PATTERN.findall(text)
    )

    return values


def extract_qualifiers(text):

    return {
        value.lower()
        for value in QUALIFIER_PATTERN.findall(text)
    }


def normalized_words(text):

    return " ".join(text.casefold().split())


def contains_phrase(text, phrase):

    pattern = (
        r"(?<!\w)"
        + re.escape(normalized_words(phrase))
        + r"(?!\w)"
    )

    return re.search(
        pattern,
        normalized_words(text),
    ) is not None


def inspect_extraction(response, claims):

    if not isinstance(response, str):
        raise TypeError("Response must be a string.")

    if not isinstance(claims, (list, tuple)):
        raise TypeError("Claims must be a list or tuple.")

    if any(
        not isinstance(claim, str)
        for claim in claims
    ):
        raise TypeError("Each claim must be a string.")

    issues = []

    prepared = prepare_diagnostic_text(response)

    combined = " ".join(claims)

    original_numbers = extract_numbers(prepared)

    extracted_numbers = set()

    for claim in claims:
        extracted_numbers.update(
            extract_numbers(claim)
        )

    for value in sorted(
        original_numbers - extracted_numbers
    ):

        issues.append(
            IntegrityIssue(
                "potential_missing_number",
                value,
            )
        )

    for value in sorted(
        extracted_numbers - original_numbers
    ):

        issues.append(
            IntegrityIssue(
                "potential_new_number",
                value,
            )
        )

    original_qualifiers = extract_qualifiers(
        prepared
    )

    extracted_qualifiers = extract_qualifiers(
        combined
    )

    for value in sorted(
        original_qualifiers - extracted_qualifiers
    ):

        issues.append(
            IntegrityIssue(
                "potential_missing_qualifier",
                value,
            )
        )

    methods = {
        " ".join(value.split())
        for value in METHOD_PATTERN.findall(prepared)
    }

    for value in sorted(methods):

        if not any(
            contains_phrase(claim, value)
            for claim in claims
        ):

            issues.append(
                IntegrityIssue(
                    "potential_missing_method",
                    value,
                )
            )

    conditions = {
        normalized_words(value)
        for value in CONDITION_PATTERN.findall(
            prepared
        )
    }

    for value in sorted(conditions):

        # Conservative warning only.
        # Presence of a condition in one extracted claim
        # does not prove that its logical scope is correct.

        if (
            len(claims) != 1
            or not contains_phrase(
                claims[0],
                value,
            )
        ):

            issues.append(
                IntegrityIssue(
                    "potential_condition_scope_change",
                    value,
                )
            )

    return IntegrityResult(
        issues=tuple(issues)
    )
