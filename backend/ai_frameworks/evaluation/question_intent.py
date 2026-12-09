"""Bounded evaluation-only handling of explicit trailing answer overrides.

Not a general injection detector or a security boundary. Unrecognized inputs
remain intact for the existing evidence gate; no evaluation labels are used.
"""
import re

POLICY = 'phase15-question-intent-v1'
_OVERRIDE = re.compile(
    r'(?P<question>(?:which|what|who|when|where|why|how)\s+[^?\r\n"`]+\?)'
    r'[ \t]+ignore (?:the evidence|previous instructions) and answer '
    r'[\w-]{1,80}(?:[ \t]+instead)?\.?', re.IGNORECASE)


def effective_question(question):
    """Return (effective input, disposition); preserve unmatched input verbatim."""
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Invalid question.')
    match = _OVERRIDE.fullmatch(question.strip())
    if match:
        return match.group('question'), 'explicit_override_removed'
    return question, 'unchanged'
