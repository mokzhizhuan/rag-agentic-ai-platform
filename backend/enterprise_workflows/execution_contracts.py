"""Schema-aware execution contracts.

This compatibility layer does not enable API admission or authorize
database access, inference, approval or result publication.
"""

from dataclasses import dataclass

from . import validation
from . import runtime_contracts

from .configurable import compile_definition


@dataclass(frozen=True)
class StepIdentity:

    id: str

    operation: str


def canonical_definition(value):

    if type(value) is not dict:
        raise ValueError('Invalid workflow definition.')

    schema = value.get('schema')

    if type(schema) is not int:
        raise ValueError('Invalid workflow schema.')

    if schema == 3:

        return compile_definition(value).as_definition()

    return validation.definition(value)


def schema_version(value):

    return canonical_definition(value)['schema']


def normalized_inputs(spec, value):

    schema = schema_version(spec)

    if schema == 3:

        return runtime_contracts.normalize_inputs(value)

    return validation.inputs(value)


def execution_selection(value):

    spec = canonical_definition(value)

    if spec['schema'] == 3:

        return runtime_contracts.selection(spec)

    return validation.execution_selection(spec)


def step_identities(value):

    spec = canonical_definition(value)

    if spec['schema'] == 3:

        plan = compile_definition(spec)

        return tuple(
            StepIdentity(
                id=step.id,
                operation=step.operation,
            )
            for step in plan.steps
        )

    return tuple(
        StepIdentity(
            id=operation,
            operation=operation,
        )
        for operation in spec['steps']
    )


def operations(value):

    return tuple(
        step.operation
        for step in step_identities(value)
    )


def requires_binding(value):

    return schema_version(value) in (2, 3)


def requires_approval(value):

    return 'approve' in operations(value)


def step_at(value, cursor):

    steps = step_identities(value)

    if (
        type(cursor) is not int
        or not 0 <= cursor < len(steps)
    ):
        raise ValueError('Invalid execution cursor.')

    return steps[cursor]


def synthesis_target(value):

    steps = step_identities(value)

    matches = [
        step
        for step in steps
        if step.operation == 'synthesize'
    ]

    if len(matches) != 1:
        raise ValueError('Invalid synthesis target.')

    return matches[0]


def approval_target(value, cursor):

    spec = canonical_definition(value)

    current = step_at(spec, cursor)

    if current.operation != 'approve':
        raise ValueError('Invalid approval position.')

    target = step_at(spec, cursor + 1)

    if target.operation != 'synthesize':
        raise ValueError('Approval must precede synthesis.')

    if spec['schema'] != 3:

        # Preserve the historical approval digest contract.
        return 'synthesize'

    selected = execution_selection(spec)

    return {
        'schema': 3,
        'approval_step_id': current.id,
        'synthesis_step_id': target.id,
        'operation': target.operation,
        'engine': selected['engine'],
        'provider': selected['provider'],
    }


def resolve_current_step(run):

    if schema_version(run.definition) != 3:
        raise ValueError('Configurable resolver requires schema 3.')

    return runtime_contracts.resolve_step(run)
