"""Offline contract tests for schema 3 workflow compilation."""

import copy
import unittest

from dataclasses import FrozenInstanceError

from .configurable import compile_definition

from .step_registry import STEP_REGISTRY, require_step


ENGINES = (
    'custom',
    'langchain',
    'llamaindex',
    'langgraph',
)


def example(engine='langchain', approval=True, evaluate=True):

    steps = [{
        'id': 'retrieve_evidence',
        'type': 'retrieve',
        'inputs': {
            'question': 'workflow.question',
            'document_ids': 'workflow.document_ids',
        },
    }]

    if approval:

        steps.append({
            'id': 'human_review',
            'type': 'approve',
            'inputs': {
                'evidence': 'retrieve_evidence.evidence',
            },
        })

    refs = {
        'question': 'workflow.question',
        'evidence': 'retrieve_evidence.evidence',
    }

    if approval:

        refs['approval'] = 'human_review.approval'

    steps.append({
        'id': 'generate_answer',
        'type': 'synthesize',
        'engine': engine,
        'provider': 'ollama',
        'inputs': refs,
    })

    if evaluate:

        steps.append({
            'id': 'validate_answer',
            'type': 'evaluate',
            'inputs': {
                'answer': 'generate_answer.answer',
                'evidence': 'retrieve_evidence.evidence',
            },
        })

    return {
        'schema': 3,
        'steps': steps,
    }


class ConfigurableWorkflowTests(unittest.TestCase):

    def test_supported_sequences(self):

        for approval in (False, True):

            for evaluate in (False, True):

                with self.subTest(
                    approval=approval,
                    evaluate=evaluate,
                ):

                    spec = example(
                        approval=approval,
                        evaluate=evaluate,
                    )

                    plan = compile_definition(spec)

                    self.assertEqual(
                        plan.requires_approval,
                        approval,
                    )

                    self.assertEqual(
                        len(plan.steps),
                        2 + int(approval) + int(evaluate),
                    )

                    self.assertEqual(plan.generation_limit, 1)

    def test_four_native_frameworks(self):

        for engine in ENGINES:

            with self.subTest(engine=engine):

                plan = compile_definition(example(engine))

                self.assertEqual(
                    plan.synthesis_step.engine,
                    engine,
                )

                self.assertEqual(
                    plan.synthesis_step.provider,
                    'ollama',
                )

    def test_canonical_round_trip(self):

        spec = example()

        plan = compile_definition(spec)

        self.assertEqual(plan.as_definition(), spec)

        self.assertEqual(
            compile_definition(plan.as_definition()),
            plan,
        )

    def test_input_mapping_order_is_irrelevant(self):

        first = example()

        second = copy.deepcopy(first)

        for step in second['steps']:

            step['inputs'] = dict(
                reversed(list(step['inputs'].items()))
            )

        self.assertEqual(
            compile_definition(first),
            compile_definition(second),
        )

    def test_plan_is_immutable(self):

        plan = compile_definition(example())

        with self.assertRaises(FrozenInstanceError):

            plan.generation_limit = 10

        with self.assertRaises(FrozenInstanceError):

            plan.steps[0].id = 'changed'

    def test_source_mutation_cannot_change_plan(self):

        spec = example()

        plan = compile_definition(spec)

        spec['steps'][0]['id'] = 'changed'

        self.assertEqual(
            plan.steps[0].id,
            'retrieve_evidence',
        )

    def test_export_mutation_cannot_change_plan(self):

        plan = compile_definition(example())

        exported = plan.as_definition()

        exported['steps'][0]['inputs']['question'] = 'changed'

        self.assertEqual(
            dict(plan.steps[0].inputs)['question'],
            'workflow.question',
        )

    def test_registry_is_immutable(self):

        with self.assertRaises(TypeError):

            STEP_REGISTRY['shell'] = None

        with self.assertRaises(FrozenInstanceError):

            require_step('retrieve').operation = 'shell'

    def test_cursor_bounds(self):

        plan = compile_definition(example())

        for cursor in range(len(plan.steps)):

            self.assertEqual(
                plan.step_at(cursor),
                plan.steps[cursor],
            )

        for cursor in (-1, 4, True, 0.0, '0', None):

            with self.subTest(cursor=cursor):

                with self.assertRaises(ValueError):

                    plan.step_at(cursor)

    def test_invalid_schema(self):

        for schema in (1, 2, 4, True, '3', None):

            spec = example()

            spec['schema'] = schema

            with self.subTest(schema=schema):

                with self.assertRaises(ValueError):

                    compile_definition(spec)

    def test_invalid_step_ids(self):

        for ident in (
            '',
            'workflow',
            '1step',
            'UPPER',
            'with.dot',
            'with space',
            'a' * 41,
            True,
            None,
        ):

            spec = example()

            spec['steps'][0]['id'] = ident

            with self.subTest(ident=ident):

                with self.assertRaises(ValueError):

                    compile_definition(spec)

    def test_duplicate_step_identity(self):

        spec = example()

        spec['steps'][1]['id'] = spec['steps'][0]['id']

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_unknown_operation(self):

        for operation in (
            'shell',
            'python',
            'http',
            'tool',
            'loop',
            'parallel',
            [],
        ):

            spec = example()

            spec['steps'][0]['type'] = operation

            with self.subTest(operation=operation):

                with self.assertRaises(ValueError):

                    compile_definition(spec)

    def test_unsupported_framework(self):

        for engine in ('langflow', 'unknown', True, []):

            with self.subTest(engine=engine):

                with self.assertRaises(ValueError):

                    compile_definition(example(engine))

    def test_paid_provider_rejected(self):

        spec = example()

        spec['steps'][2]['provider'] = 'openai'

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_unknown_top_level_field(self):

        spec = example()

        spec['url'] = 'http://localhost'

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_unexpected_step_fields(self):

        for key in (
            'url',
            'code',
            'command',
            'prompt',
            'timeout',
            'model',
        ):

            spec = example()

            spec['steps'][2][key] = 'unexpected'

            with self.subTest(key=key):

                with self.assertRaises(ValueError):

                    compile_definition(spec)

    def test_forward_reference_rejected(self):

        spec = example()

        spec['steps'][1]['inputs']['evidence'] = (
            'generate_answer.answer'
        )

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_unknown_reference_rejected(self):

        spec = example()

        spec['steps'][2]['inputs']['evidence'] = (
            'unknown.evidence'
        )

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_wrong_reference_type_rejected(self):

        spec = example()

        spec['steps'][2]['inputs']['evidence'] = (
            'workflow.question'
        )

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_approval_dependency_cannot_be_omitted(self):

        spec = example()

        del spec['steps'][2]['inputs']['approval']

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_approval_reference_cannot_be_substituted(self):

        spec = example()

        spec['steps'][2]['inputs']['approval'] = (
            'workflow.question'
        )

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_wrong_evaluation_reference(self):

        spec = example()

        spec['steps'][3]['inputs']['answer'] = (
            'retrieve_evidence.evidence'
        )

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_repeated_synthesis_rejected(self):

        spec = example()

        extra = copy.deepcopy(spec['steps'][2])

        extra['id'] = 'second_answer'

        spec['steps'].insert(3, extra)

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_missing_synthesis_rejected(self):

        spec = example(evaluate=False)

        spec['steps'].pop()

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_invalid_order_rejected(self):

        spec = example()

        spec['steps'][1], spec['steps'][2] = (
            spec['steps'][2],
            spec['steps'][1],
        )

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_excessive_steps_rejected(self):

        spec = example()

        spec['steps'] *= 3

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_arbitrary_expression_rejected(self):

        spec = example()

        spec['steps'][0]['inputs']['question'] = (
            'workflow.question + expression'
        )

        with self.assertRaises(ValueError):

            compile_definition(spec)

    def test_missing_required_input_rejected(self):

        spec = example()

        del spec['steps'][0]['inputs']['document_ids']

        with self.assertRaises(ValueError):

            compile_definition(spec)
