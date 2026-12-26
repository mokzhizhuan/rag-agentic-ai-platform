"""Real PostgreSQL evidence tests for schema 2 workflows."""

from unittest.mock import patch
from uuid import uuid4

from django.db import connection, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from knowledge.models import KnowledgeDocument, KnowledgeChunk
from knowledge.embeddings import config

from . import adapters, synthesis
from .execution import claim, step, decide, process_one
from .models import Workflow, WorkflowVersion, WorkflowRun
from core.test_people import people, signed_in


ROOT = '/api/workflows/'

OWNER = 'phase16-evidence-owner-a'
OTHER = 'phase16-evidence-owner-b'

QUESTION = 'Project Bluebird authentication service?'

TEXT_A = 'Project Bluebird authentication service is Keycloak.'
TEXT_B = 'Project Bluebird authentication service is Auth0.'

CONFIG = {
    'generation_model': 'llama3.2',
    'embedding_model': 'nomic-embed-text',
}


@people(OWNER)
class RealEvidenceTests(TransactionTestCase):

    def setUp(self):

        self.assertEqual(
            connection.vendor,
            'postgresql',
        )

        self.assertEqual(
            connection.settings_dict['NAME'],
            'test_ragdb',
        )

        self.mock(
            'os.environ',
            environment=True,
        )

        self.client = APIClient()

        self.client.force_authenticate(
            user=signed_in(OWNER)
        )

        self.other = APIClient()

        self.other.force_authenticate(
            user=signed_in(OTHER)
        )

        self.doc_a, self.chunk_a = self.document(
            OWNER,
            'synthetic-a.txt',
            TEXT_A,
        )

        self.doc_b, self.chunk_b = self.document(
            OTHER,
            'synthetic-b.txt',
            TEXT_B,
        )

        self.config = self.mock(
            'enterprise_workflows.synthesis.configuration',
            return_value=CONFIG.copy(),
        )

        self.retrieve = self.mock(
            'enterprise_workflows.adapters.retrieve',
            return_value=[self.reference(self.chunk_a)],
        )

        self.generate = self.mock(
            'enterprise_workflows.synthesis.synthesize',
            side_effect=self.outcome,
        )

    def mock(self, target, environment=False, **kwargs):

        if environment:

            patcher = patch.dict('os.environ', {
                'RAG_TASK_EXECUTION_MODE': 'celery',
                'RAG_PHASE13_QUOTAS': '0',
                'EMBEDDING_PROVIDER': 'ollama',
            })

        else:

            patcher = patch(target, **kwargs)

        result = patcher.start()

        self.addCleanup(patcher.stop)

        return result

    def document(self, owner, filename, text):

        provider, model = config()

        doc = KnowledgeDocument.objects.create(
            owner_sub=owner,
            filename=filename,
            file=filename,
            byte_size=len(text.encode('utf-8')),
            status='ready',
            embedding_provider=provider,
            embedding_model=model,
        )

        chunk = KnowledgeChunk.objects.create(
            document=doc,
            index=0,
            text=text,
            embedding=[1.0, 0.0],
        )

        return doc, chunk

    def reference(self, chunk):

        return adapters.reference({
            'document_id': chunk.document_id,
            'chunk_index': chunk.index,
            'filename': chunk.document.filename,
            'page': chunk.page,
            'text': chunk.text,
        })

    def outcome(self, engine, question, evidence):

        self.assertEqual(question, QUESTION)

        self.assertEqual(
            evidence[0]['document_id'],
            self.doc_a.pk,
        )

        self.assertIn(
            TEXT_A,
            evidence[0]['excerpts'],
        )

        self.assertNotIn(
            TEXT_B,
            str(evidence),
        )

        return synthesis.SynthesisResult(
            engine=engine,
            model='llama3.2',
            answer=TEXT_A + ' [1]',
            grounding_status='literal_match',
            generation_performed=True,
        )

    def version(self, engine='langchain'):

        spec = {
            'schema': 2,
            'engine': engine,
            'provider': 'ollama',
            'steps': [
                'retrieve',
                'approve',
                'synthesize',
            ],
        }

        workflow = Workflow.objects.create(
            owner_sub=OWNER,
            name='Synthetic real evidence workflow',
        )

        return WorkflowVersion.objects.create(
            workflow=workflow,
            number=1,
            definition=spec,
            published=True,
        )

    def make_run(self, engine='langchain'):

        version = self.version(engine)

        return WorkflowRun.objects.create(
            owner_sub=OWNER,
            version=version,
            request_id=uuid4(),
            definition=version.definition,
            inputs={
                'question': QUESTION,
                'document_ids': [self.doc_a.pk],
            },
        )

    def tick(self, run):

        self.assertEqual(claim(), run.pk)

        step(run.pk)

        run.refresh_from_db()

    def approve(self, run):

        self.tick(run)
        self.tick(run)

        self.assertEqual(
            run.status,
            'awaiting_approval',
        )

        ident = run.approval['id']

        with transaction.atomic():

            current = (
                WorkflowRun.objects
                .select_for_update()
                .get(pk=run.pk)
            )

            self.assertTrue(
                decide(current, ident, 'approve')
            )

        run.refresh_from_db()

        self.assertTrue(run.approval_binding)

    def assert_blocked(self, run):

        self.assertTrue(process_one())

        run.refresh_from_db()

        self.assertIn(
            run.status,
            ('failed', 'interrupted'),
        )

        self.assertEqual(run.answer, '')
        self.assertEqual(run.provenance, {})

        self.generate.assert_not_called()

    def test_authorized_real_evidence(self):

        run = self.make_run()

        self.approve(run)

        self.tick(run)

        self.assertEqual(run.status, 'completed')
        self.assertEqual(run.answer, TEXT_A + ' [1]')

        self.generate.assert_called_once()

    def test_cross_owner_scope_admission_rejected(self):

        version = self.version()

        count = WorkflowRun.objects.count()

        response = self.client.post(
            ROOT + 'runs/',
            {
                'workflow_id': str(version.workflow_id),
                'version': version.number,
                'request_id': str(uuid4()),
                'inputs': {
                    'question': QUESTION,
                    'document_ids': [self.doc_b.pk],
                },
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            WorkflowRun.objects.count(),
            count,
        )

        self.generate.assert_not_called()

    def test_cross_owner_evidence_rejected(self):

        run = self.make_run()

        self.retrieve.return_value = [
            self.reference(self.chunk_b)
        ]

        self.assert_blocked(run)

    def test_modified_chunk_after_approval(self):

        run = self.make_run()

        self.approve(run)

        self.chunk_a.text = 'Changed source evidence.'

        self.chunk_a.save(update_fields=['text'])

        self.assert_blocked(run)

    def test_deleted_document_after_approval(self):

        run = self.make_run()

        self.approve(run)

        self.doc_a.delete()

        self.assert_blocked(run)

    def test_changed_document_owner_after_approval(self):

        run = self.make_run()

        self.approve(run)

        self.doc_a.owner_sub = OTHER

        self.doc_a.save(update_fields=['owner_sub'])

        self.assert_blocked(run)

    def test_changed_evidence_withholds_completed_output(self):

        run = self.make_run()

        self.approve(run)

        self.tick(run)

        self.assertEqual(run.status, 'completed')

        self.chunk_a.text = 'Replaced evidence.'

        self.chunk_a.save(update_fields=['text'])

        response = self.client.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            response.data['output_unavailable']
        )

        self.assertEqual(response.data['answer'], '')
        self.assertEqual(response.data['sources'], [])
        self.assertEqual(response.data['provenance'], {})

    def test_authorized_completed_result_api(self):

        run = self.make_run()

        self.approve(run)

        self.tick(run)

        response = self.client.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data['answer'],
            TEXT_A + ' [1]',
        )

        self.assertEqual(
            response.data['sources'][0]['document_id'],
            self.doc_a.pk,
        )

        self.assertEqual(
            response.data['provenance']['engine'],
            'langchain',
        )

        denied = self.other.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(denied.status_code, 404)


    def assert_competing_lock_rejected(self, table, pk):

        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections, DatabaseError

        allowed = {
            'knowledge_knowledgedocument',
            'knowledge_knowledgechunk',
        }

        self.assertIn(table, allowed)

        def attempt():

            db = connections['default']

            try:

                with transaction.atomic():

                    with db.cursor() as cursor:

                        cursor.execute(
                            f'SELECT id FROM {table} '
                            'WHERE id = %s FOR UPDATE NOWAIT',
                            [pk],
                        )

                return 'acquired'

            except DatabaseError as exc:

                cause = exc.__cause__

                return (
                    getattr(cause, 'sqlstate', None)
                    or getattr(cause, 'pgcode', None)
                    or 'unknown'
                )

            finally:

                db.close()

        with ThreadPoolExecutor(max_workers=1) as pool:

            result = pool.submit(attempt).result(timeout=15)

        self.assertEqual(result, '55P03')

    def test_document_publication_lock(self):

        from .publication import lock_evidence

        with transaction.atomic():

            lock_evidence(
                OWNER,
                [self.reference(self.chunk_a)],
                [self.doc_a.pk],
            )

            self.assert_competing_lock_rejected(
                KnowledgeDocument._meta.db_table,
                self.doc_a.pk,
            )

    def test_chunk_publication_lock(self):

        from .publication import lock_evidence

        with transaction.atomic():

            lock_evidence(
                OWNER,
                [self.reference(self.chunk_a)],
                [self.doc_a.pk],
            )

            self.assert_competing_lock_rejected(
                KnowledgeChunk._meta.db_table,
                self.chunk_a.pk,
            )

    def test_publication_requires_transaction(self):

        from .publication import lock_evidence

        with self.assertRaises(ValueError):

            lock_evidence(
                OWNER,
                [self.reference(self.chunk_a)],
                [self.doc_a.pk],
            )

    def test_workflow_unpublished_after_generation(self):

        run = self.make_run()

        self.approve(run)

        def generate(engine, question, evidence):

            WorkflowVersion.objects.filter(
                pk=run.version_id
            ).update(published=False)

            return self.outcome(
                engine, question, evidence
            )

        self.generate.side_effect = generate

        self.assertTrue(process_one())

        run.refresh_from_db()

        self.assertEqual(run.status, 'interrupted')
        self.assertEqual(run.answer, '')
        self.assertEqual(run.provenance, {})

    def test_completed_unpublished_workflow_withheld(self):

        run = self.make_run()

        self.approve(run)
        self.tick(run)

        self.assertEqual(run.status, 'completed')

        WorkflowVersion.objects.filter(
            pk=run.version_id
        ).update(published=False)

        response = self.client.get(
            ROOT + 'runs/' + str(run.pk) + '/'
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['output_unavailable'])
        self.assertEqual(response.data['answer'], '')
        self.assertEqual(response.data['provenance'], {})
