"""Schema-aware execution contracts.

This compatibility layer does not enable API admission or authorize
database access, inference, approval or result publication.
"""

from dataclasses import dataclass

from . import validation
from . import runtime_contracts, tool_workflow, artifact_workflow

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

    if schema == 5:
        return artifact_workflow.compile_definition_five(value)

    if schema == 4:
        return tool_workflow.compile_definition_four(value)

    if schema == 3:

        return compile_definition(value).as_definition()

    return validation.definition(value)


def schema_version(value):

    return canonical_definition(value)['schema']


def normalized_inputs(spec, value):

    schema = schema_version(spec)

    if schema in (3, 4, 5):

        return runtime_contracts.normalize_inputs(value)

    return validation.inputs(value)


def execution_selection(value):

    spec = canonical_definition(value)

    if spec['schema'] == 5:
        base = artifact_workflow.projection(spec)
        return runtime_contracts.selection(tool_workflow.projection(base) if base['schema']==4 else base)

    if spec['schema'] == 4:
        return runtime_contracts.selection(tool_workflow.projection(spec))

    if spec['schema'] == 3:

        return runtime_contracts.selection(spec)

    return validation.execution_selection(spec)


def step_identities(value):

    spec = canonical_definition(value)

    if spec['schema'] in (4, 5):
        return tuple(StepIdentity(s['id'], s['type']) for s in spec['steps'])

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

    return schema_version(value) in (2, 3, 4, 5)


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

    if spec['schema'] == 5:
        return artifact_workflow.approval_target(spec)

    if spec['schema'] == 4:
        return tool_workflow.approval_target(spec)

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

    if schema_version(run.definition) == 5:
        return artifact_workflow.resolve_step(run)

    if schema_version(run.definition) == 4:
        return tool_workflow.resolve_step(run)

    if schema_version(run.definition) != 3:
        raise ValueError('Configurable resolver requires schema 3.')

    return runtime_contracts.resolve_step(run)
