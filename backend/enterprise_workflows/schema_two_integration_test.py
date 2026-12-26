"""Phase 16 schema 2 enterprise workflow integration tests."""

import copy
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from knowledge.grounding import ABSTENTION

from . import adapters, bindings, synthesis
from .execution import claim, step, decide, cancel, process_one
from .models import Workflow, WorkflowVersion, WorkflowRun
from .validation import TEMPLATES
from core.test_people import people, signed_in


ROOT = '/api/workflows/'

OWNER = 'phase16-workflow-owner-a'
OTHER = 'phase16-workflow-owner-b'

QUESTION = 'Project Bluebird authentication service?'
TEXT = 'Project Bluebird authentication service is Keycloak.'
ANSWER = TEXT + ' [1]'

REGISTRY = [{
    'citation_id': 1,
    'document_id': 101,
    'chunk_index': 0,
    'filename': 'synthetic.txt',
    'page': None,
    'excerpts': [TEXT],
}]

REFERENCES = [{
    'document_id': 101,
    'chunk_index': 0,
    'digest': 'synthetic-reference',
}]

CONFIG = {
    'generation_model': 'llama3.2',
    'embedding_model': 'nomic-embed-text',
}

ENGINES = (
    'custom',
    'langchain',
    'llamaindex',
    'langgraph',
)


@people(OWNER, OTHER)
class SchemaTwoTests(TransactionTestCase):

    def setUp(self):

        self.assertEqual(connection.vendor, 'postgresql')

        self.assertEqual(
            connection.settings_dict['NAME'],
            'test_ragdb',
        )

        self.client = APIClient()
        self.client.force_authenticate(
            user=signed_in(OWNER)
        )

        self.other = APIClient()
        self.other.force_authenticate(
            user=signed_in(OTHER)
        )

        env = patch.dict('os.environ', {
            'RAG_TASK_EXECUTION_MODE': 'celery',
            'RAG_PHASE13_QUOTAS': '0',
            'EMBEDDING_PROVIDER': 'ollama',
        })

        env.start()
        self.addCleanup(env.stop)

        self.registry = copy.deepcopy(REGISTRY)

        self.evidence_lock = self.mock(
            'enterprise_workflows.publication.lock_evidence',
            return_value=None,
        )

        self.config = self.mock(
            'enterprise_workflows.synthesis.configuration',
            return_value=copy.deepcopy(CONFIG),
        )

        self.retrieve = self.mock(
            'enterprise_workflows.adapters.retrieve',
            return_value=copy.deepcopy(REFERENCES),
        )

        self.reconstruct = self.mock(
            'enterprise_workflows.adapters.registry',
            side_effect=lambda *args: copy.deepcopy(
                self.registry
            ),
        )

        self.api_registry = self.mock(
            'enterprise_workflows.views.registry',
            side_effect=lambda *args: copy.deepcopy(
                self.registry
            ),
        )

        self.generate = self.mock(
            'enterprise_workflows.synthesis.synthesize',
            side_effect=self.outcome,
        )

    def mock(self, target, **kwargs):

        patcher = patch(target, **kwargs)

        result = patcher.start()

        self.addCleanup(patcher.stop)

        return result

    def outcome(self, engine, question, evidence):

        return synthesis.SynthesisResult(
            engine=engine,
            model='llama3.2',
            answer=ANSWER,
            grounding_status='literal_match',
            generation_performed=True,
        )

    def make_run(
        self,
        engine='langchain',
        template='approved-investigation',
    ):

        spec = {
            'schema': 2,
            'engine': engine,
            'provider': 'ollama',
            'steps': list(TEMPLATES[template]),
        }

        workflow = Workflow.objects.create(
            owner_sub=OWNER,
            name='Synthetic Phase 16 workflow',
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

    def tick(self, run):

        self.assertEqual(claim(), run.pk)

        step(run.pk)

        run.refresh_from_db()

    def prepare_approval(self, run):

        self.tick(run)

        self.assertTrue(run.execution_binding)

        self.tick(run)

        self.assertEqual(
            run.status,
            'awaiting_approval',
        )

        return run.approval['id']

    def approve(self, run):

        ident = self.prepare_approval(run)

        with transaction.atomic():

            current = (
                WorkflowRun.objects.select_for_update()
                .get(pk=run.pk)
            )

            self.assertTrue(
                decide(current, ident, 'approve')
            )

        run.refresh_from_db()

        self.assertEqual(run.status, 'queued')
        self.assertEqual(run.approval, {})
        self.assertTrue(run.approval_binding)

    def assert_interrupted(self, run):

        self.assertTrue(process_one())

        run.refresh_from_db()

        self.assertEqual(run.status, 'interrupted')
        self.assertEqual(run.answer, '')
        self.assertEqual(run.provenance, {})

    def test_four_framework_dispatch(self):

        for engine in ENGINES:

            with self.subTest(engine=engine):

                run = self.make_run(
                    engine,
                    'knowledge-research',
                )

                self.tick(run)
                self.tick(run)

                self.assertEqual(run.status, 'completed')

                self.assertEqual(
                    run.provenance['engine'],
                    engine,
                )

                self.assertEqual(
                    run.provenance['provider'],
                    'ollama',
                )

                self.assertEqual(run.answer, ANSWER)

                self.generate.assert_called_with(
                    engine, QUESTION, REGISTRY
                )

        self.assertEqual(self.generate.call_count, 4)

        self.assertEqual(self.retrieve.call_count, 4)

    def test_approved_workflow_completes(self):

        run = self.make_run()

        self.approve(run)

        self.tick(run)

        self.assertEqual(run.status, 'completed')
        self.assertTrue(run.approval_binding)
        self.assertTrue(run.execution_binding)
        self.assertEqual(run.answer, ANSWER)

        self.generate.assert_called_once()

        self.retrieve.assert_called_once()

    def test_approval_replay_rejected(self):

        run = self.make_run()

        ident = self.prepare_approval(run)

        with transaction.atomic():

            current = (
                WorkflowRun.objects.select_for_update()
                .get(pk=run.pk)
            )

            self.assertTrue(
                decide(current, ident, 'approve')
            )

            self.assertFalse(
                decide(current, ident, 'approve')
            )

        run.refresh_from_db()

        self.assertTrue(run.approval_binding)

    def test_evidence_changed_before_approval(self):

        run = self.make_run()

        ident = self.prepare_approval(run)

        self.registry[0]['excerpts'] = [
            'Different evidence.'
        ]

        with transaction.atomic():

            current = (
                WorkflowRun.objects.select_for_update()
                .get(pk=run.pk)
            )

            self.assertFalse(
                decide(current, ident, 'approve')
            )

        run.refresh_from_db()

        self.assertEqual(run.status, 'failed')

        self.generate.assert_not_called()

    def test_evidence_changed_after_approval(self):

        run = self.make_run()

        self.approve(run)

        self.registry[0]['excerpts'] = [
            'Different evidence.'
        ]

        self.assert_interrupted(run)

        self.generate.assert_not_called()

    def test_missing_approval_binding_rejected(self):

        run = self.make_run()

        self.approve(run)

        run.approval_binding = {}
        run.save(update_fields=['approval_binding'])

        self.assert_interrupted(run)

        self.generate.assert_not_called()

    def test_missing_execution_binding_rejected(self):

        run = self.make_run(
            template='knowledge-research'
        )

        self.tick(run)

        run.execution_binding = {}
        run.save(update_fields=['execution_binding'])

        self.assert_interrupted(run)

        self.generate.assert_not_called()

    def test_configuration_drift_before_generation(self):

        run = self.make_run()

        self.approve(run)

        self.config.return_value = dict(
            CONFIG,
            generation_model='different-model',
        )

        self.assert_interrupted(run)

        self.generate.assert_not_called()

    def test_configuration_drift_after_generation(self):

        run = self.make_run()

        self.approve(run)

        def generate(engine, question, evidence):

            self.config.return_value = dict(
                CONFIG,
                generation_model='changed-model',
            )

            return self.outcome(
                engine, question, evidence
            )

        self.generate.side_effect = generate

        self.assert_interrupted(run)

        self.generate.assert_called_once()

    def test_late_evidence_change_discards_answer(self):

        run = self.make_run()

        self.approve(run)

        def generate(engine, question, evidence):

            self.registry[0]['excerpts'] = [
                'Different evidence.'
            ]

            return self.outcome(
                engine, question, evidence
            )

        self.generate.side_effect = generate

        self.assert_interrupted(run)

        self.generate.assert_called_once()

    def test_late_cancellation_discards_answer(self):

        run = self.make_run()

        self.approve(run)

        def generate(engine, question, evidence):

            with transaction.atomic():

                current = (
                    WorkflowRun.objects
                    .select_for_update()
                    .get(pk=run.pk)
                )

                cancel(current)

            return self.outcome(
                engine, question, evidence
            )

        self.generate.side_effect = generate

        self.tick(run)

        self.assertEqual(run.status, 'cancelled')
        self.assertEqual(run.answer, '')
        self.assertEqual(run.provenance, {})

    def test_wrong_framework_result_rejected(self):

        run = self.make_run('langchain')

        self.approve(run)

        self.generate.side_effect = None

        self.generate.return_value = self.outcome(
            'llamaindex', QUESTION, REGISTRY
        )

        self.assert_interrupted(run)

    def test_ungrounded_answer_rejected(self):

        run = self.make_run()

        self.approve(run)

        self.generate.side_effect = None

        self.generate.return_value = (
            synthesis.SynthesisResult(
                engine='langchain',
                model='llama3.2',
                answer='Unsupported answer [99]',
                grounding_status='literal_match',
                generation_performed=True,
            )
        )

        self.tick(run)

        self.assertEqual(run.status, 'failed')
        self.assertEqual(run.answer, '')
        self.assertEqual(run.provenance, {})

    def test_empty_evidence_abstention(self):

        run = self.make_run(
            template='knowledge-research'
        )

        self.registry = []
        self.retrieve.return_value = []

        self.generate.side_effect = None

        self.generate.return_value = (
            synthesis.SynthesisResult(
                engine='langchain',
                model='llama3.2',
                answer=ABSTENTION,
                grounding_status='insufficient_evidence',
                generation_performed=False,
            )
        )

        self.tick(run)
        self.tick(run)

        self.assertEqual(run.status, 'completed')
        self.assertEqual(run.answer, ABSTENTION)

        self.assertFalse(
            run.provenance['generation_performed']
        )

    def test_evaluation_workflow(self):

        run = self.make_run(
            template='quality-evaluation'
        )

        self.approve(run)

        self.tick(run)

        self.assertEqual(run.status, 'queued')

        self.tick(run)

        self.assertEqual(run.status, 'completed')

        self.assertEqual(
            run.evaluation['status'],
            'literal_match',
        )

    def test_completed_provenance_api(self):

        run = self.make_run()

        self.approve(run)
        self.tick(run)

        response = self.client.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data['provenance']['engine'],
            'langchain',
        )

        self.assertEqual(
            response.data['answer'],
            ANSWER,
        )

        for field in (
            'approval_binding',
            'execution_binding',
            'configuration_digest',
        ):

            self.assertNotIn(field, response.data)

    def test_completed_output_withheld_after_change(self):

        run = self.make_run()

        self.approve(run)
        self.tick(run)

        self.registry[0]['excerpts'] = [
            'Different evidence.'
        ]

        response = self.client.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['output_unavailable'])
        self.assertEqual(response.data['answer'], '')
        self.assertEqual(response.data['provenance'], {})

    def test_cross_owner_completed_result_denied(self):

        run = self.make_run()

        self.approve(run)
        self.tick(run)

        response = self.other.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 404)

    def test_langflow_queue_admission_rejected(self):

        run = self.make_run('langflow')

        body = {
            'workflow_id': str(run.version.workflow_id),
            'version': run.version.number,
            'request_id': str(uuid4()),
            'inputs': {
                'question': QUESTION,
                'document_ids': [101],
            },
        }

        count = WorkflowRun.objects.count()

        response = self.client.post(
            ROOT + 'runs/',
            body,
            format='json',
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            WorkflowRun.objects.count(),
            count,
        )

        self.generate.assert_not_called()

    def test_langflow_worker_dispatch_rejected(self):

        run = self.make_run('langflow')

        self.assert_interrupted(run)

        self.retrieve.assert_not_called()

        self.generate.assert_not_called()


    def test_wrong_generation_model_rejected(self):

        from dataclasses import replace

        run = self.make_run()
        self.approve(run)

        self.generate.side_effect = None
        self.generate.return_value = replace(
            self.outcome('langchain', QUESTION, REGISTRY),
            model='unexpected-model',
        )

        self.assert_interrupted(run)

    def test_unknown_grounding_status_rejected(self):

        from dataclasses import replace

        run = self.make_run()
        self.approve(run)

        self.generate.side_effect = None
        self.generate.return_value = replace(
            self.outcome('langchain', QUESTION, REGISTRY),
            grounding_status='unverified',
        )

        self.assert_interrupted(run)

    def test_invalid_generation_indicator_rejected(self):

        from dataclasses import replace

        run = self.make_run()
        self.approve(run)

        self.generate.side_effect = None
        self.generate.return_value = replace(
            self.outcome('langchain', QUESTION, REGISTRY),
            generation_performed=1,
        )

        self.assert_interrupted(run)

    def test_inconsistent_abstention_rejected(self):

        from dataclasses import replace

        run = self.make_run()
        self.approve(run)

        self.generate.side_effect = None
        self.generate.return_value = replace(
            self.outcome('langchain', QUESTION, REGISTRY),
            answer=ABSTENTION,
        )

        self.assert_interrupted(run)

    def test_tampered_provenance_api_withheld(self):

        run = self.make_run()
        self.approve(run)
        self.tick(run)

        self.assertEqual(run.status, 'completed')

        run.provenance['model'] = 'unexpected-model'

        run.save(update_fields=['provenance'])

        response = self.client.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['output_unavailable'])
        self.assertEqual(response.data['answer'], '')
        self.assertEqual(response.data['provenance'], {})

    def test_missing_provenance_api_withheld(self):

        run = self.make_run()
        self.approve(run)
        self.tick(run)

        self.assertEqual(run.status, 'completed')

        run.provenance = {}
        run.save(update_fields=['provenance'])

        response = self.client.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['output_unavailable'])
        self.assertEqual(response.data['answer'], '')
        self.assertEqual(response.data['provenance'], {})
