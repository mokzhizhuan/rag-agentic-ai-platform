"""Strict validation of enterprise synthesis provenance."""

from ai_frameworks.langgraph_agent.security import safe_text
from knowledge.grounding import ABSTENTION

from .bindings import require_supported_execution


POLICY = 'extractive-grounding-v1'

FIELDS = frozenset({
    'engine',
    'provider',
    'model',
    'grounding_status',
    'generation_performed',
    'policy',
})

STATUS_GENERATED = {
    'literal_match': True,
    'extractive_fallback': True,
    'fallback_abstained': True,
    'insufficient_evidence': False,
}

ABSTAINED = frozenset({
    'fallback_abstained',
    'insufficient_evidence',
})


def validate(run, value, answer):

    if type(value) is not dict or set(value) != FIELDS:
        raise ValueError('Invalid provenance fields.')

    selection = require_supported_execution(run.definition)

    if (
        value['engine'] != selection['engine']
        or value['provider'] != selection['provider']
    ):
        raise ValueError('Invalid provenance framework.')

    if type(value['model']) is not str:
        raise ValueError('Invalid provenance model.')

    model = safe_text(
        value['model'], 120, multiline=False
    )

    if (
        model != value['model']
        or model != run.execution_binding.get('generation_model')
    ):
        raise ValueError('Unexpected provenance model.')

    status = value['grounding_status']

    if type(status) is not str or status not in STATUS_GENERATED:
        raise ValueError('Invalid grounding status.')

    generated = value['generation_performed']

    if (
        type(generated) is not bool
        or generated != STATUS_GENERATED[status]
    ):
        raise ValueError('Invalid generation indicator.')

    if value['policy'] != POLICY:
        raise ValueError('Unexpected grounding policy.')

    if type(answer) is not str or safe_text(answer, 4000) != answer:
        raise ValueError('Invalid synthesis answer.')

    if (answer == ABSTENTION) != (status in ABSTAINED):
        raise ValueError('Inconsistent abstention status.')

    return dict(value)
