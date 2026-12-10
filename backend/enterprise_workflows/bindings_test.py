"""Synthetic tests for durable execution and approval identity."""

import copy
import unittest
from types import SimpleNamespace

from enterprise_workflows import bindings


QUESTION = 'Project Bluebird authentication service?'

EVIDENCE = [{
    'citation_id': 1,
    'excerpts': [
        'Project Bluebird authentication service is Keycloak.'
    ],
}]


class BindingTests(unittest.TestCase):

    def setUp(self):

        self.run = SimpleNamespace(
            pk='synthetic-run',
            version_id=1,
            owner_sub='synthetic-owner',
            definition={
                'schema': 2,
                'steps': ['retrieve', 'approve', 'synthesize'],
                'engine': 'langchain',
                'provider': 'ollama',
            },
            inputs={
                'question': QUESTION,
                'document_ids': [1],
            },
            evidence=[{
                'document_id': 1,
                'chunk_index': 0,
                'digest': 'synthetic',
            }],
        )

        self.registry = copy.deepcopy(EVIDENCE)

        self.binding = bindings.create_binding(
            self.run,
            self.registry,
        )

    def verify(self):

        return bindings.verify_binding(
            self.run,
            self.registry,
            self.binding,
        )

    def test_matching_binding(self):

        self.assertTrue(self.verify())

    def test_owner_change_rejected(self):

        self.run.owner_sub = 'different-owner'

        with self.assertRaises(ValueError):
            self.verify()

    def test_framework_change_rejected(self):

        self.run.definition['engine'] = 'llamaindex'

        with self.assertRaises(ValueError):
            self.verify()

    def test_question_change_rejected(self):

        self.run.inputs['question'] = 'Different question?'

        with self.assertRaises(ValueError):
            self.verify()

    def test_document_scope_change_rejected(self):

        self.run.inputs['document_ids'] = [2]

        with self.assertRaises(ValueError):
            self.verify()

    def test_reference_change_rejected(self):

        self.run.evidence[0]['document_id'] = 2

        with self.assertRaises(ValueError):
            self.verify()

    def test_excerpt_change_rejected(self):

        self.registry[0]['excerpts'] = [
            'Project Bluebird authentication service is Auth0.'
        ]

        with self.assertRaises(ValueError):
            self.verify()

    def test_version_change_rejected(self):

        self.run.version_id = 2

        with self.assertRaises(ValueError):
            self.verify()

    def test_run_change_rejected(self):

        self.run.pk = 'different-run'

        with self.assertRaises(ValueError):
            self.verify()

    def test_missing_binding_rejected(self):

        self.binding = {}

        with self.assertRaises(ValueError):
            self.verify()

    def test_langflow_execution_rejected(self):

        self.run.definition['engine'] = 'langflow'

        with self.assertRaises(ValueError):
            bindings.create_binding(self.run, self.registry)

    def test_schema_one_compatibility(self):

        self.run.definition = {
            'schema': 1,
            'steps': ['retrieve', 'synthesize'],
        }

        self.assertEqual(
            bindings.require_supported_execution(
                self.run.definition
            ),
            {'engine': 'custom', 'provider': 'ollama'},
        )

    def test_consumed_approval_binding(self):

        approval = {
            'id': 'synthetic-approval',
            'digest': 'synthetic-digest',
        }

        binding = bindings.create_approval_binding(
            self.run,
            self.registry,
            approval,
        )

        self.assertTrue(
            bindings.verify_approval_binding(
                self.run,
                self.registry,
                binding,
            )
        )

    def test_approval_identity_change_rejected(self):

        binding = bindings.create_approval_binding(
            self.run,
            self.registry,
            {
                'id': 'synthetic-approval',
                'digest': 'synthetic-digest',
            },
        )

        binding['approval_id'] = 'different-approval'

        with self.assertRaises(ValueError):

            bindings.verify_approval_binding(
                self.run,
                self.registry,
                binding,
            )

    def test_post_approval_evidence_change_rejected(self):

        binding = bindings.create_approval_binding(
            self.run,
            self.registry,
            {
                'id': 'synthetic-approval',
                'digest': 'synthetic-digest',
            },
        )

        self.registry[0]['excerpts'] = [
            'Different evidence.'
        ]

        with self.assertRaises(ValueError):

            bindings.verify_approval_binding(
                self.run,
                self.registry,
                binding,
            )


if __name__ == '__main__':
    unittest.main()
