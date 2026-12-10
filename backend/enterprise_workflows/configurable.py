"""Compile closed schema 3 definitions without executing operations."""

import re

from dataclasses import dataclass

from ai_frameworks.capabilities import require_capability

from .step_registry import (
    WORKFLOW_INPUTS,
    require_step,
    validate_input_names,
)


SCHEMA = 3

MAX_STEPS = 8

MAX_GENERATION_CALLS = 1

STEP_ID = re.compile(r'[a-z][a-z0-9_]{0,39}', re.ASCII)

SUPPORTED_SEQUENCES = frozenset({

    ('retrieve', 'synthesize'),

    ('retrieve', 'synthesize', 'evaluate'),

    ('retrieve', 'approve', 'synthesize'),

    ('retrieve', 'approve', 'synthesize', 'evaluate'),

})


@dataclass(frozen=True)
class CompiledStep:

    id: str

    operation: str

    inputs: tuple

    outputs: tuple

    engine: str = ''

    provider: str = ''

    generation_limit: int = 0


@dataclass(frozen=True)
class ExecutionPlan:

    schema: int

    steps: tuple

    generation_limit: int

    @property
    def operations(self):

        return tuple(step.operation for step in self.steps)

    @property
    def requires_approval(self):

        return 'approve' in self.operations

    @property
    def synthesis_step(self):

        return next(
            step for step in self.steps
            if step.operation == 'synthesize'
        )

    def step_at(self, cursor):

        if type(cursor) is not int:
            raise ValueError('Invalid execution cursor.')

        if not 0 <= cursor < len(self.steps):
            raise ValueError('Execution cursor outside plan.')

        return self.steps[cursor]

    def as_definition(self):

        rows = []

        for step in self.steps:

            row = {
                'id': step.id,
                'type': step.operation,
                'inputs': dict(step.inputs),
            }

            if step.engine:

                row.update(
                    engine=step.engine,
                    provider=step.provider,
                )

            rows.append(row)

        return {
            'schema': self.schema,
            'steps': rows,
        }


def compile_definition(value):

    if type(value) is not dict:
        raise ValueError('Invalid configurable workflow.')

    if set(value) != {'schema', 'steps'}:
        raise ValueError('Invalid workflow fields.')

    if type(value['schema']) is not int or value['schema'] != SCHEMA:
        raise ValueError('Unsupported configurable schema.')

    rows = value['steps']

    if type(rows) is not list or not 2 <= len(rows) <= MAX_STEPS:
        raise ValueError('Invalid workflow step count.')

    available = set(WORKFLOW_INPUTS)

    identities = set()

    producers = {}

    compiled = []

    generation_limit = 0

    for row in rows:

        if type(row) is not dict:
            raise ValueError('Invalid step definition.')

        ident = row.get('id')

        if (
            type(ident) is not str
            or STEP_ID.fullmatch(ident) is None
            or ident == 'workflow'
            or ident in identities
        ):
            raise ValueError('Invalid or duplicate step identity.')

        operation = row.get('type')

        contract = require_step(operation)

        expected_fields = {'id', 'type', 'inputs'}

        engine = ''
        provider = ''

        if contract.framework_required:

            expected_fields.update({'engine', 'provider'})

        if set(row) != expected_fields:
            raise ValueError('Unexpected step fields.')

        if operation in producers:
            raise ValueError('Repeated operation is not supported.')

        if contract.framework_required:

            engine = row['engine']
            provider = row['provider']

            if type(provider) is not str or provider != 'ollama':
                raise ValueError('Local workflow provider required.')

            require_capability(
                'enterprise_synthesis',
                engine,
                provider,
            )

        input_refs = row['inputs']

        validate_input_names(contract, input_refs)

        if any(ref not in available for ref in input_refs.values()):
            raise ValueError('Unknown or forward input reference.')

        # Enforce semantic roles as well as reference existence.
        # An answer cannot replace evidence, for example.
        if operation == 'retrieve':

            expected_inputs = {
                'question': 'workflow.question',
                'document_ids': 'workflow.document_ids',
            }

        elif operation == 'approve':

            if 'retrieve' not in producers:
                raise ValueError('Approval requires retrieved evidence.')

            expected_inputs = {
                'evidence': producers['retrieve'] + '.evidence',
            }

        elif operation == 'synthesize':

            if 'retrieve' not in producers:
                raise ValueError('Synthesis requires retrieved evidence.')

            expected_inputs = {
                'question': 'workflow.question',
                'evidence': producers['retrieve'] + '.evidence',
            }

            if 'approve' in producers:

                expected_inputs['approval'] = (
                    producers['approve'] + '.approval'
                )

        elif operation == 'evaluate':

            if 'synthesize' not in producers or 'retrieve' not in producers:
                raise ValueError('Evaluation requires answer and evidence.')

            expected_inputs = {
                'answer': producers['synthesize'] + '.answer',
                'evidence': producers['retrieve'] + '.evidence',
            }

        else:
            raise ValueError('Unknown execution operation.')

        if input_refs != expected_inputs:
            raise ValueError('Invalid typed input dependencies.')

        generation_limit += contract.generation_limit

        if generation_limit > MAX_GENERATION_CALLS:
            raise ValueError('Generation budget exceeded.')

        compiled.append(
            CompiledStep(
                id=ident,
                operation=operation,
                inputs=tuple(sorted(input_refs.items())),
                outputs=contract.outputs,
                engine=engine,
                provider=provider,
                generation_limit=contract.generation_limit,
            )
        )

        identities.add(ident)

        producers[operation] = ident

        available.update(
            ident + '.' + output
            for output in contract.outputs
        )

    operations = tuple(
        step.operation for step in compiled
    )

    if operations not in SUPPORTED_SEQUENCES:
        raise ValueError('Unsupported sequential workflow.')

    return ExecutionPlan(
        schema=SCHEMA,
        steps=tuple(compiled),
        generation_limit=generation_limit,
    )
