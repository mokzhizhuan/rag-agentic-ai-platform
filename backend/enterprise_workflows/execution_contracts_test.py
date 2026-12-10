"""Schema compatibility and approval target contract tests."""

import copy
import unittest

from . import execution_contracts as contracts
from . import validation

from .configurable_test import example, ENGINES
from .runtime_contracts_test import fixture, QUESTION


class ExecutionContractTests(unittest.TestCase):

    def legacy(self, schema, steps, engine='langchain'):

        spec = {
            'schema': schema,
            'steps': list(steps),
        }

        if schema == 2:

            spec.update(
                engine=engine,
                provider='ollama',
            )

        return spec

    def test_legacy_definitions_unchanged(self):

        for schema in (1, 2):

            for steps in validation.TEMPLATES.values():

                spec = self.legacy(schema, steps)

                self.assertEqual(
                    contracts.canonical_definition(spec),
                    validation.definition(spec),
                )

    def test_schema_three_definition(self):

        spec = example()

        self.assertEqual(
            contracts.canonical_definition(spec),
            spec,
        )

    def test_schema_version(self):

        for schema in (1, 2):

            spec = self.legacy(
                schema,
                ['retrieve', 'synthesize'],
            )

            self.assertEqual(
                contracts.schema_version(spec),
                schema,
            )

        self.assertEqual(
            contracts.schema_version(example()),
            3,
        )

    def test_legacy_inputs_unchanged(self):

        data = {'question': QUESTION}

        for schema in (1, 2):

            spec = self.legacy(
                schema,
                ['retrieve', 'synthesize'],
            )

            self.assertEqual(
                contracts.normalized_inputs(spec, data),
                validation.inputs(data),
            )

    def test_schema_three_scope_required(self):

        with self.assertRaises(ValueError):

            contracts.normalized_inputs(
                example(),
                {'question': QUESTION},
            )

    def test_schema_three_scope_normalized(self):

        self.assertEqual(
            contracts.normalized_inputs(
                example(),
                {
                    'question': QUESTION,
                    'document_ids': [2, 1],
                },
            ),
            {
                'question': QUESTION,
                'document_ids': [1, 2],
            },
        )

    def test_legacy_framework_selection(self):

        for schema in (1, 2):

            spec = self.legacy(
                schema,
                ['retrieve', 'synthesize'],
            )

            self.assertEqual(
                contracts.execution_selection(spec),
                validation.execution_selection(spec),
            )

    def test_configurable_framework_selection(self):

        for engine in ENGINES:

            self.assertEqual(
                contracts.execution_selection(example(engine)),
                {
                    'engine': engine,
                    'provider': 'ollama',
                },
            )

    def test_legacy_operations(self):

        for schema in (1, 2):

            for steps in validation.TEMPLATES.values():

                self.assertEqual(
                    contracts.operations(
                        self.legacy(schema, steps)
                    ),
                    tuple(steps),
                )

    def test_configurable_operations(self):

        self.assertEqual(
            contracts.operations(example()),
            (
                'retrieve',
                'approve',
                'synthesize',
                'evaluate',
            ),
        )

    def test_binding_requirements(self):

        for schema in (1, 2):

            spec = self.legacy(
                schema,
                ['retrieve', 'synthesize'],
            )

            self.assertEqual(
                contracts.requires_binding(spec),
                schema == 2,
            )

        self.assertTrue(
            contracts.requires_binding(example())
        )

    def test_approval_requirements(self):

        for approval in (False, True):

            self.assertEqual(
                contracts.requires_approval(
                    example(approval=approval)
                ),
                approval,
            )

    def test_configurable_step_identity(self):

        step = contracts.step_at(example(), 2)

        self.assertEqual(step.id, 'generate_answer')

        self.assertEqual(
            step.operation,
            'synthesize',
        )

    def test_invalid_cursors(self):

        for cursor in (-1, 4, True, 1.0, None):

            with self.subTest(cursor=cursor):

                with self.assertRaises(ValueError):

                    contracts.step_at(example(), cursor)

    def test_legacy_approval_target_unchanged(self):

        for schema in (1, 2):

            spec = self.legacy(
                schema,
                ['retrieve', 'approve', 'synthesize'],
            )

            self.assertEqual(
                contracts.approval_target(spec, 1),
                'synthesize',
            )

    def test_configurable_approval_target(self):

        self.assertEqual(
            contracts.approval_target(example(), 1),
            {
                'schema': 3,
                'approval_step_id': 'human_review',
                'synthesis_step_id': 'generate_answer',
                'operation': 'synthesize',
                'engine': 'langchain',
                'provider': 'ollama',
            },
        )

    def test_approval_target_framework_changes(self):

        self.assertNotEqual(
            contracts.approval_target(
                example('custom'), 1
            ),
            contracts.approval_target(
                example('langchain'), 1
            ),
        )

    def test_approval_target_identity_changes(self):

        spec = copy.deepcopy(example())

        spec['steps'][2]['id'] = 'alternate_answer'

        spec['steps'][3]['inputs']['answer'] = (
            'alternate_answer.answer'
        )

        self.assertNotEqual(
            contracts.approval_target(spec, 1),
            contracts.approval_target(example(), 1),
        )

    def test_invalid_approval_position(self):

        for cursor in (0, 2, 3, 4):

            with self.subTest(cursor=cursor):

                with self.assertRaises(ValueError):

                    contracts.approval_target(
                        example(), cursor
                    )

    def test_synthesis_target(self):

        target = contracts.synthesis_target(example())

        self.assertEqual(target.id, 'generate_answer')

        self.assertEqual(target.operation, 'synthesize')

    def test_current_step_resolution(self):

        step, data = contracts.resolve_current_step(
            fixture(2)
        )

        self.assertEqual(step.id, 'generate_answer')

        self.assertEqual(data['question'], QUESTION)

        self.assertIn('approval', data)

    def test_invalid_schema_rejected(self):

        for schema in (True, '3', 4, None):

            with self.subTest(schema=schema):

                with self.assertRaises(ValueError):

                    contracts.canonical_definition({
                        'schema': schema,
                        'steps': [],
                    })

    def test_legacy_admission_still_blocked(self):

        with self.assertRaises(ValueError):

            validation.definition(example())
