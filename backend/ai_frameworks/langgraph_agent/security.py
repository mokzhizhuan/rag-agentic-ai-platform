"""Narrow, deterministic agent security boundaries (not a prompt-injection classifier).

No secret values are read from configuration and no rejected values are logged.
Only recognizable credential formats are detected; arbitrary secrets are not.
"""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

_CREDENTIAL = re.compile(
    r'(?i)(?:\bsk-(?:proj-|svcacct-)?[a-z0-9_-]{20,}|'
    r'\b(?:gh[pousr]_[a-z0-9]{30,}|github_pat_[a-z0-9_]{30,})|'
    r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|'
    r'\beyJ[a-z0-9_-]{8,}\.eyJ[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}|'
    r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|'
    r'\b(?:OPENAI_API_KEY|LANGSMITH_API_KEY|LANGFLOW_API_KEY|LANGFUSE_SECRET_KEY|'
    r'DJANGO_SECRET_KEY|POSTGRES_PASSWORD)\s*[:=]\s*[\"\']?[a-z0-9_./+=!@#$%&*-]{8,}|'
    r'\b(?:authorization\s*[:=]\s*)?bearer\s+[a-z0-9_./+=-]{20,})'
)
_BIDI = frozenset('\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')


def safe_text(value, maximum, *, minimum=1, multiline=True):
    """Validate raw length before stripping; reject controls and known credentials."""
    if not isinstance(value, str) or len(value) > maximum or len(value.strip()) < minimum:
        raise ValueError('Unsafe agent text.')
    permitted = '\t\n\r' if multiline else ''
    if any(c in _BIDI or (unicodedata.category(c) in ('Cc', 'Cs') and c not in permitted) for c in value):
        raise ValueError('Unsafe agent text.')
    if _CREDENTIAL.search(value):
        raise ValueError('Unsafe agent text.')
    return value.strip()


def safe_owner(value):
    if safe_text(value, 120, multiline=False) != value:
        raise ValueError('Invalid agent identity.')
    return value


def numeric_output(value):
    if not isinstance(value, str) or len(value) > 100 or not re.fullmatch(r'-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?', value):
        raise ValueError('Invalid calculator output.')
    try:
        number = Decimal(value)
        if not number.is_finite() or abs(number) > 10**15:
            raise ValueError('Invalid calculator output.')
    except (InvalidOperation, ArithmeticError):
        raise ValueError('Invalid calculator output.') from None
    return value


def publication_guard(passages, owner, answer):
    """Point-in-time authorization check, before saving or emitting an answer."""
    safe_owner(owner)
    safe_text(answer, 4000)
    if type(passages) is not list or len(passages)>8:
        raise ValueError('Invalid agent evidence.')
    if passages:
        from .mcp_local.client import verify_scope
        verify_scope(passages, owner)
