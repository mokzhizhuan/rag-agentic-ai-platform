"""Synthetic tests for the approved-evidence synthesis boundary."""

import unittest
from unittest.mock import patch

from knowledge.grounding import ABSTENTION
from enterprise_workflows.validation import (
    definition,
    execution_selection,
    TEMPLATES,
)
from enterprise_workflows import synthesis


QUESTION = 'Project Bluebird authentication service?'

TEXT = 'Project Bluebird authentication service is Keycloak.'

EVIDENCE = [{
    'citation_id': 1,
    'excerpts': [TEXT],
}]

ANSWER = TEXT + ' [1]'

CONFIG = {
    'generation_model': 'llama3.2',
    'embedding_model': 'nomic-embed-text',
}


class DefinitionTests(unittest.TestCase):

    def test_legacy_templates_unchanged(self):

        for steps in TEMPLATES.values():

            spec = {'schema': 1, 'steps': steps}

            self.assertEqual(definition(spec), spec)

            self.assertEqual(
                execution_selection(spec),
                {'engine': 'custom', 'provider': 'ollama'},
            )

    def test_schema_two_frameworks(self):

        for engine in (
            'custom', 'langchain', 'llamaindex',
            'langgraph', 'langflow',
        ):

            spec = {
                'schema': 2,
                'steps': ['retrieve', 'synthesize'],
                'engine': engine,
                'provider': 'ollama',
            }

            self.assertEqual(definition(spec), spec)

    def test_schema_two_paid_provider_rejected(self):

        with self.assertRaises(ValueError):

            definition({
                'schema': 2,
                'steps': ['retrieve', 'synthesize'],
                'engine': 'custom',
                'provider': 'openai',
            })

    def test_unknown_engine_rejected(self):

        with self.assertRaises(ValueError):

            definition({
                'schema': 2,
                'steps': ['retrieve', 'synthesize'],
                'engine': 'unknown',
                'provider': 'ollama',
            })

    def test_extra_destination_rejected(self):

        with self.assertRaises(ValueError):

            definition({
                'schema': 2,
                'steps': ['retrieve', 'synthesize'],
                'engine': 'custom',
                'provider': 'ollama',
                'url': 'http://localhost',
            })


class SynthesisTests(unittest.TestCase):

    def setUp(self):

        self.config = patch.object(
            synthesis,
            'configuration',
            return_value=CONFIG,
        ).start()

        self.generate = patch.object(
            synthesis,
            'native_tokens',
            side_effect=lambda *args: (token for token in [ANSWER]),
        ).start()

        self.addCleanup(patch.stopall)

    def test_native_frameworks(self):

        for engine in ('custom', 'langchain', 'llamaindex'):

            result = synthesis.synthesize(
                engine, QUESTION, EVIDENCE
            )

            self.assertEqual(result.engine, engine)
            self.assertEqual(result.answer, ANSWER)
            self.assertEqual(
                result.grounding_status, 'literal_match'
            )
            self.assertTrue(result.generation_performed)

        self.assertEqual(self.generate.call_count, 3)

    def test_langgraph_single_generation_node(self):

        result = synthesis.synthesize(
            'langgraph', QUESTION, EVIDENCE
        )

        self.assertEqual(result.engine, 'langgraph')
        self.assertEqual(result.answer, ANSWER)
        self.generate.assert_called_once()

        self.assertEqual(
            self.generate.call_args.args[0],
            'custom',
        )

    def test_no_evidence_no_generation(self):

        result = synthesis.synthesize(
            'custom', QUESTION, []
        )

        self.assertEqual(result.answer, ABSTENTION)
        self.assertFalse(result.generation_performed)
        self.generate.assert_not_called()

    def test_unsupported_answer_recovers_evidence(self):

        self.generate.side_effect = (
            lambda *args: (token for token in ['Invented answer [99]'])
        )

        result = synthesis.synthesize(
            'custom', QUESTION, EVIDENCE
        )

        self.assertEqual(
            result.grounding_status,
            'extractive_fallback',
        )

        self.assertEqual(result.answer, ANSWER)

    def test_unrelated_question_abstains(self):

        result = synthesis.synthesize(
            'custom',
            'Project Bluebird lunar submarine?',
            EVIDENCE,
        )

        self.assertEqual(result.answer, ABSTENTION)
        self.generate.assert_not_called()

    def test_citation_order_rejected(self):

        with self.assertRaises(ValueError):

            synthesis.synthesize(
                'custom',
                QUESTION,
                [{
                    'citation_id': 2,
                    'excerpts': [TEXT],
                }],
            )

        self.generate.assert_not_called()

    def test_context_limit_rejected(self):

        with self.assertRaises(ValueError):

            synthesis.synthesize(
                'custom',
                QUESTION,
                [{
                    'citation_id': 1,
                    'excerpts': ['x' * 1201],
                }],
            )

    def test_configuration_change_rejected(self):

        self.config.side_effect = [
            CONFIG,
            dict(CONFIG, generation_model='changed'),
        ]

        with self.assertRaises(ValueError):

            synthesis.synthesize(
                'custom', QUESTION, EVIDENCE
            )

    def test_only_excerpts_reach_prompt(self):

        evidence = [{
            'citation_id': 1,
            'excerpts': [TEXT],
            'text': 'Omitted private source content',
            'filename': 'private-file.txt',
            'document_id': 999,
        }]

        synthesis.synthesize(
            'custom', QUESTION, evidence
        )

        prompt = self.generate.call_args.args[2]

        self.assertIn(TEXT, prompt)
        self.assertNotIn('Omitted private source content', prompt)
        self.assertNotIn('private-file.txt', prompt)

    def test_langflow_dispatch_disabled(self):

        with self.assertRaises(ValueError):

            synthesis.synthesize(
                'langflow', QUESTION, EVIDENCE
            )

        self.generate.assert_not_called()


if __name__ == '__main__':
    unittest.main()
