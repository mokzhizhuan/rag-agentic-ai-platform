"""Structural runtime contracts for configurable workflow execution.

These helpers do not authorize execution. Database ownership,
evidence reconstruction, binding verification and publication
remain responsibilities of the existing security layer.
"""

import re

from copy import deepcopy

from .configurable import compile_definition
from .validation import inputs


REFERENCE_DIGEST = re.compile(r'[0-9a-f]{64}', re.ASCII)

ACTIVE = frozenset({
    'queued',
    'running',
    'awaiting_approval',
})

SUPPORTED_STATES = ACTIVE | {'completed'}


def normalize_inputs(value):

    data = inputs(value)

    # Schema 3 requires an explicit document scope.
    # Legacy schema 1 and 2 behavior remains unchanged.
    if data['document_ids'] is None:
        raise ValueError('Explicit document scope required.')

    return data


def selection(value):

    plan = compile_definition(value)

    step = plan.synthesis_step

    return {
        'engine': step.engine,
        'provider': step.provider,
    }


def validate_references(value, document_ids):

    if type(value) is not list or len(value) > 8:
        raise ValueError('Invalid evidence references.')

    allowed = set(document_ids)

    seen = set()

    for row in value:

        if type(row) is not dict or set(row) != {
            'document_id',
            'chunk_index',
            'digest',
        }:
            raise ValueError('Invalid evidence reference fields.')

        document_id = row['document_id']
        chunk_index = row['chunk_index']
        fingerprint = row['digest']

        if (
            type(document_id) is not int
            or document_id not in allowed
            or type(chunk_index) is not int
            or not 0 <= chunk_index <= 2147483647
        ):
            raise ValueError('Invalid evidence reference identity.')

        if (
            type(fingerprint) is not str
            or REFERENCE_DIGEST.fullmatch(fingerprint) is None
        ):
            raise ValueError('Invalid evidence fingerprint.')

        identity = (document_id, chunk_index)

        if identity in seen:
            raise ValueError('Duplicate evidence reference.')

        seen.add(identity)

    return deepcopy(value)


def validate_state(run):

    plan = compile_definition(run.definition)

    data = normalize_inputs(run.inputs)

    if data != run.inputs:
        raise ValueError('Noncanonical workflow inputs.')

    cursor = run.cursor

    if (
        type(cursor) is not int
        or not 0 <= cursor <= len(plan.steps)
    ):
        raise ValueError('Invalid persisted cursor.')

    if (
        type(run.status) is not str
        or run.status not in SUPPORTED_STATES
    ):
        raise ValueError('Invalid executable workflow state.')

    if (run.status == 'completed') != (
        cursor == len(plan.steps)
    ):
        raise ValueError('Inconsistent terminal cursor.')

    if type(run.cancel_requested) is not bool:
        raise ValueError('Invalid cancellation indicator.')

    if run.cancel_requested:
        raise ValueError('Cancelled execution cannot proceed.')

    completed = {
        step.operation
        for step in plan.steps[:cursor]
    }

    for field in (
        'execution_binding',
        'approval_binding',
        'approval',
        'provenance',
        'evaluation',
    ):

        if type(getattr(run, field)) is not dict:
            raise ValueError('Invalid persisted mapping.')

    if type(run.answer) is not str:
        raise ValueError('Invalid persisted answer.')

    evidence = validate_references(
        run.evidence,
        data['document_ids'],
    )

    if 'retrieve' in completed:

        if not run.execution_binding:
            raise ValueError('Missing runtime binding.')

    elif evidence or run.execution_binding:

        raise ValueError('Unexpected retrieval output.')

    if ('approve' in completed) != bool(
        run.approval_binding
    ):
        raise ValueError('Inconsistent approval output.')

    if 'synthesize' in completed:

        if (
            not run.answer
            or len(run.answer) > 4000
            or not run.provenance
        ):
            raise ValueError('Missing synthesis output.')

        selected = selection(run.definition)

        for key, expected in selected.items():

            if run.provenance.get(key) != expected:
                raise ValueError('Unexpected synthesis selection.')

    elif run.answer or run.provenance:

        raise ValueError('Unexpected synthesis output.')

    if ('evaluate' in completed) != bool(
        run.evaluation
    ):
        raise ValueError('Inconsistent evaluation output.')

    if run.status == 'awaiting_approval':

        current = plan.step_at(cursor)

        if current.operation != 'approve':
            raise ValueError('Invalid approval position.')

        if set(run.approval) != {
            'id', 'expires_at', 'digest'
        }:
            raise ValueError('Invalid pending approval fields.')

        if any(
            type(value) is not str or not value
            for value in run.approval.values()
        ):
            raise ValueError('Invalid pending approval value.')

    elif run.approval:

        raise ValueError('Unexpected pending approval.')

    return plan


def available_outputs(run):

    plan = validate_state(run)

    data = normalize_inputs(run.inputs)

    outputs = {
        'workflow.question': data['question'],
        'workflow.document_ids': data['document_ids'],
    }

    for step in plan.steps[:run.cursor]:

        prefix = step.id + '.'

        if step.operation == 'retrieve':

            outputs[prefix + 'evidence'] = run.evidence

        elif step.operation == 'approve':

            outputs[prefix + 'approval'] = run.approval_binding

        elif step.operation == 'synthesize':

            outputs[prefix + 'answer'] = run.answer

            outputs[prefix + 'provenance'] = run.provenance

        elif step.operation == 'evaluate':

            outputs[prefix + 'evaluation'] = run.evaluation

    # Do not expose mutable model-field references to callers.
    return deepcopy(outputs)


def resolve_step(run):

    if run.status != 'running':
        raise ValueError('Workflow step is not running.')

    plan = validate_state(run)

    step = plan.step_at(run.cursor)

    outputs = available_outputs(run)

    resolved = {}

    for name, reference in step.inputs:

        if reference not in outputs:
            raise ValueError('Unresolved step dependency.')

        resolved[name] = outputs[reference]

    return step, resolved
