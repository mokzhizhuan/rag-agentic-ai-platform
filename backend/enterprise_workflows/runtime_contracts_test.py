"""Structural runtime contract regression tests."""

import unittest

from types import SimpleNamespace

from .configurable_test import example, ENGINES

from .runtime_contracts import (
    normalize_inputs,
    selection,
    validate_references,
    validate_state,
    available_outputs,
    resolve_step,
)


QUESTION = 'What does Project Bluebird use for authentication?'

REFERENCE = {
    'document_id': 101,
    'chunk_index': 0,
    'digest': 'a' * 64,
}


def fixture(cursor=0, engine='langchain',
            approval=True, evaluate=True):

    spec = example(
        engine,
        approval=approval,
        evaluate=evaluate,
    )

    operations = [
        step['type']
        for step in spec['steps']
    ]

    completed = set(operations[:cursor])

    return SimpleNamespace(

        definition=spec,

        inputs={
            'question': QUESTION,
            'document_ids': [101],
        },

        cursor=cursor,

        status=(
            'completed'
            if cursor == len(operations)
            else 'running'
        ),

        cancel_requested=False,

        evidence=(
            [dict(REFERENCE)]
            if 'retrieve' in completed else []
        ),

        execution_binding=(
            {'synthetic': 'runtime'}
            if 'retrieve' in completed else {}
        ),

        approval_binding=(
            {'synthetic': 'approval'}
            if 'approve' in completed else {}
        ),

        approval={},

        answer=(
            'Project Bluebird uses Keycloak for authentication. [1]'
            if 'synthesize' in completed else ''
        ),

        provenance=(
            {'engine': engine, 'provider': 'ollama'}
            if 'synthesize' in completed else {}
        ),

        evaluation=(
            {'status': 'literal_match'}
            if 'evaluate' in completed else {}
        ),
    )


class RuntimeContractTests(unittest.TestCase):

    def test_all_supported_state_sequences(self):

        for engine in ENGINES:

            for approval in (False, True):

                for evaluate in (False, True):

                    count = 2 + int(approval) + int(evaluate)

                    for cursor in range(count + 1):

                        with self.subTest(
                            engine=engine,
                            approval=approval,
                            evaluate=evaluate,
                            cursor=cursor,
                        ):

                            run = fixture(
                                cursor,
                                engine,
                                approval,
                                evaluate,
                            )

                            validate_state(run)

    def test_resolve_retrieval_inputs(self):

        step, data = resolve_step(fixture())

        self.assertEqual(step.operation, 'retrieve')

        self.assertEqual(data, {
            'question': QUESTION,
            'document_ids': [101],
        })

    def test_resolve_approval_inputs(self):

        step, data = resolve_step(fixture(1))

        self.assertEqual(step.operation, 'approve')

        self.assertEqual(data, {
            'evidence': [REFERENCE],
        })

    def test_resolve_approved_synthesis_inputs(self):

        step, data = resolve_step(fixture(2))

        self.assertEqual(step.operation, 'synthesize')
        self.assertEqual(step.engine, 'langchain')

        self.assertEqual(data, {
            'question': QUESTION,
            'evidence': [REFERENCE],
            'approval': {'synthetic': 'approval'},
        })

    def test_resolve_unapproved_synthesis_inputs(self):

        run = fixture(1, approval=False)

        step, data = resolve_step(run)

        self.assertEqual(step.operation, 'synthesize')

        self.assertNotIn('approval', data)

    def test_resolve_evaluation_inputs(self):

        run = fixture(3)

        step, data = resolve_step(run)

        self.assertEqual(step.operation, 'evaluate')

        self.assertEqual(data, {
            'answer': run.answer,
            'evidence': [REFERENCE],
        })

    def test_four_framework_selections(self):

        for engine in ENGINES:

            self.assertEqual(
                selection(example(engine)),
                {'engine': engine, 'provider': 'ollama'},
            )

    def test_explicit_document_scope_required(self):

        for data in (
            {'question': QUESTION},
            {'question': QUESTION, 'document_ids': None},
            {'question': QUESTION, 'document_ids': []},
        ):

            with self.subTest(data=data):

                with self.assertRaises(ValueError):

                    normalize_inputs(data)

    def test_reference_outside_scope_rejected(self):

        with self.assertRaises(ValueError):

            validate_references([REFERENCE], [999])

    def test_invalid_reference_fields_rejected(self):

        for row in (
            dict(REFERENCE, document_id=True),
            dict(REFERENCE, chunk_index=-1),
            dict(REFERENCE, digest='invalid'),
            dict(REFERENCE, raw_text='unexpected'),
        ):

            with self.subTest(row=row):

                with self.assertRaises(ValueError):

                    validate_references([row], [101])

    def test_duplicate_reference_rejected(self):

        with self.assertRaises(ValueError):

            validate_references(
                [REFERENCE, REFERENCE], [101]
            )

    def test_empty_evidence_allowed(self):

        run = fixture(2)

        run.evidence = []

        step, data = resolve_step(run)

        self.assertEqual(step.operation, 'synthesize')

        self.assertEqual(data['evidence'], [])

    def test_invalid_cursor_rejected(self):

        for cursor in (-1, 5, True, 1.0):

            run = fixture()

            run.cursor = cursor

            with self.subTest(cursor=cursor):

                with self.assertRaises(ValueError):

                    validate_state(run)

    def test_future_outputs_rejected(self):

        mutations = {
            'evidence': [REFERENCE],
            'execution_binding': {'unexpected': True},
            'approval_binding': {'unexpected': True},
            'answer': 'Unexpected answer',
            'provenance': {'unexpected': True},
            'evaluation': {'unexpected': True},
        }

        for field, value in mutations.items():

            run = fixture()

            setattr(run, field, value)

            with self.subTest(field=field):

                with self.assertRaises(ValueError):

                    validate_state(run)

    def test_missing_prior_outputs_rejected(self):

        for field in (
            'execution_binding',
            'approval_binding',
            'answer',
            'provenance',
        ):

            run = fixture(3)

            setattr(
                run,
                field,
                '' if field == 'answer' else {},
            )

            with self.subTest(field=field):

                with self.assertRaises(ValueError):

                    validate_state(run)

    def test_approval_wait_state(self):

        run = fixture(1)

        run.status = 'awaiting_approval'

        run.approval = {
            'id': 'synthetic-id',
            'expires_at': 'synthetic-expiry',
            'digest': 'synthetic-digest',
        }

        validate_state(run)

        with self.assertRaises(ValueError):

            resolve_step(run)

        run.cursor = 2

        with self.assertRaises(ValueError):

            validate_state(run)

    def test_wrong_framework_provenance_rejected(self):

        run = fixture(3)

        run.provenance['engine'] = 'custom'

        with self.assertRaises(ValueError):

            validate_state(run)

    def test_cancelled_run_rejected(self):

        run = fixture(2)

        run.cancel_requested = True

        with self.assertRaises(ValueError):

            resolve_step(run)

    def test_completed_run_cannot_execute(self):

        run = fixture(4)

        validate_state(run)

        with self.assertRaises(ValueError):

            resolve_step(run)

    def test_resolved_outputs_are_independent(self):

        run = fixture(2)

        outputs = available_outputs(run)

        outputs['retrieve_evidence.evidence'][0][
            'document_id'
        ] = 999

        _, data = resolve_step(run)

        data['approval']['synthetic'] = 'changed'

        self.assertEqual(run.evidence[0]['document_id'], 101)

        self.assertEqual(
            run.approval_binding,
            {'synthetic': 'approval'},
        )
