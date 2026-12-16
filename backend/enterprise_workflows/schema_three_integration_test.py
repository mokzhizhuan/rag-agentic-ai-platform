"""Configurable schema 3 durable execution tests."""

from uuid import uuid4

from django.db import transaction

from . import bindings
from .configurable_test import example
from .execution import decide, process_one
from .models import Workflow, WorkflowVersion, WorkflowRun
from .schema_two_integration_test import (
    SchemaTwoTests,
    OWNER,
    QUESTION,
    REFERENCES,
    ANSWER,
)


class SchemaThreeTests(SchemaTwoTests):

    def setUp(self):

        super().setUp()

        self.retrieve.return_value = [
            dict(ref, digest='a' * 64)
            for ref in REFERENCES
        ]

    def make_run(
        self,
        engine='langchain',
        template='approved-investigation',
    ):

        spec = example(
            engine=engine,
            approval=template in (
                'approved-investigation',
                'quality-evaluation',
            ),
            evaluate=template in (
                'document-analysis',
                'quality-evaluation',
            ),
        )

        workflow = Workflow.objects.create(
            owner_sub=OWNER,
            name='Synthetic schema 3 workflow',
        )

        version = WorkflowVersion.objects.create(
            workflow=workflow,
            number=1,
            definition=spec,
            published=True,
        )

        return WorkflowRun.objects.create(
            owner_sub=OWNER,
            version=version,
            request_id=uuid4(),
            definition=spec,
            inputs={
                'question': QUESTION,
                'document_ids': [101],
            },
        )

    def test_schema_three_approval_binding_version(self):

        run = self.make_run()

        self.approve(run)

        self.assertEqual(
            run.approval_binding['schema'],
            'enterprise-approval-binding-v2',
        )

        self.assertEqual(
            run.approval_binding['target']['synthesis_step_id'],
            'generate_answer',
        )

        self.tick(run)

        self.assertEqual(run.status, 'completed')

        self.assertEqual(run.answer, ANSWER)

    def test_schema_three_runtime_binding_tamper(self):

        run = self.make_run()

        self.approve(run)

        run.execution_binding['configuration_digest'] = '0' * 64

        run.save(update_fields=['execution_binding'])

        self.assert_interrupted(run)

        self.generate.assert_not_called()

    def test_schema_three_approval_target_tamper(self):

        run = self.make_run()

        self.approve(run)

        run.approval_binding['target']['synthesis_step_id'] = (
            'alternate_answer'
        )

        run.save(update_fields=['approval_binding'])

        self.assert_interrupted(run)

        self.generate.assert_not_called()

    def test_schema_three_invalid_cursor(self):

        run = self.make_run()

        run.cursor = 100

        run.save(update_fields=['cursor'])

        self.assert_interrupted(run)

        self.generate.assert_not_called()

    def test_schema_three_explicit_scope_required(self):

        run = self.make_run()

        body = {
            'workflow_id': str(run.version.workflow_id),
            'version': run.version.number,
            'request_id': str(uuid4()),
            'inputs': {
                'question': QUESTION,
            },
        }

        count = WorkflowRun.objects.count()

        response = self.client.post(
            '/api/workflows/runs/',
            body,
            format='json',
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            WorkflowRun.objects.count(),
            count,
        )

    def test_schema_three_api_response(self):

        run = self.make_run()

        self.approve(run)

        self.tick(run)

        response = self.client.get(
            '/api/workflows/runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(response.data['schema'], 3)

        self.assertEqual(
            response.data['steps'],
            ['retrieve', 'approve', 'synthesize'],
        )

        self.assertEqual(
            response.data['configurable_steps'],
            run.definition['steps'],
        )

        self.assertEqual(response.data['answer'], ANSWER)

    def test_schema_three_definition_admission(self):

        response = self.client.post(
            '/api/workflows/definitions/',
            {
                'name': 'Configurable workflow',
                'definition': example(),
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)

    def test_schema_three_invalid_definition_rejected(self):

        spec = example()

        spec['steps'][0]['type'] = 'shell'

        response = self.client.post(
            '/api/workflows/definitions/',
            {
                'name': 'Invalid configurable workflow',
                'definition': spec,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_schema_three_approval_replay(self):

        run = self.make_run()

        ident = self.prepare_approval(run)

        with transaction.atomic():

            current = WorkflowRun.objects.select_for_update().get(
                pk=run.pk
            )

            self.assertTrue(decide(current, ident, 'approve'))

            self.assertFalse(decide(current, ident, 'approve'))

    def test_schema_three_runtime_digest_relationship(self):

        run = self.make_run()

        self.approve(run)

        registry = self.registry

        self.assertTrue(
            bindings.verify_approval_binding(
                run, registry, run.approval_binding
            )
        )

        run.execution_binding['configuration_digest'] = '1' * 64

        with self.assertRaises(ValueError):
            bindings.verify_approval_binding(
                run, registry, run.approval_binding
            )

    def test_langflow_queue_admission_rejected(self):

        response = self.client.post(
            '/api/workflows/definitions/',
            {
                'name': 'Unavailable framework',
                'definition': example('langflow'),
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_langflow_worker_dispatch_rejected(self):

        run = self.make_run()

        spec = run.definition

        for step in spec['steps']:

            if step['type'] == 'synthesize':
                step['engine'] = 'langflow'

        run.version.definition = spec

        run.version.save(update_fields=['definition'])

        run.definition = spec

        run.save(update_fields=['definition'])

        self.assertTrue(process_one())

        run.refresh_from_db()

        self.assertEqual(run.status, 'interrupted')

        self.retrieve.assert_not_called()

        self.generate.assert_not_called()

