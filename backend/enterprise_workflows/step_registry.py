"""Closed registry for configurable enterprise workflow steps."""

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class StepContract:
    operation: str
    required_inputs: tuple
    optional_inputs: tuple
    outputs: tuple
    framework_required: bool = False
    generation_limit: int = 0


STEP_REGISTRY = MappingProxyType({

    'retrieve': StepContract(
        operation='retrieve',
        required_inputs=('question', 'document_ids'),
        optional_inputs=(),
        outputs=('evidence',),
    ),

    'approve': StepContract(
        operation='approve',
        required_inputs=('evidence',),
        optional_inputs=(),
        outputs=('approval',),
    ),

    'synthesize': StepContract(
        operation='synthesize',
        required_inputs=('question', 'evidence'),
        optional_inputs=('approval',),
        outputs=('answer', 'provenance'),
        framework_required=True,
        generation_limit=1,
    ),

    'evaluate': StepContract(
        operation='evaluate',
        required_inputs=('answer', 'evidence'),
        optional_inputs=(),
        outputs=('evaluation',),
    ),

})


WORKFLOW_INPUTS = frozenset({
    'workflow.question',
    'workflow.document_ids',
})


def require_step(operation):

    if type(operation) is not str:
        raise ValueError('Invalid workflow operation.')

    contract = STEP_REGISTRY.get(operation)

    if contract is None:
        raise ValueError('Unsupported workflow operation.')

    return contract


def validate_input_names(contract, value):

    if type(value) is not dict:
        raise ValueError('Invalid step inputs.')

    required = set(contract.required_inputs)

    allowed = required | set(contract.optional_inputs)

    supplied = set(value)

    if not required <= supplied or supplied - allowed:
        raise ValueError('Invalid step input fields.')

    if any(type(ref) is not str for ref in value.values()):
        raise ValueError('Invalid input reference.')

    return True
