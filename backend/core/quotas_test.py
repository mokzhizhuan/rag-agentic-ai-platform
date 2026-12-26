"""PostgreSQL-backed admission tests. No model inference or external calls."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import os
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections, transaction, OperationalError
from django.db.models import F
from django.http import StreamingHttpResponse
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import Throttled
from rest_framework.test import APIRequestFactory, force_authenticate

from artifacts.jobs import GenerationJob
from artifacts.job_views import generation_jobs, generation_job_detail
from chat.durable_views import runs
from chat.views import ask_stream
from core.management.commands.quota_maintenance import prune_old_counters
from core.models import QuotaCounter
from core import quotas as q
from core.views import health, me
from knowledge.models import KnowledgeDocument
from knowledge.views import document_detail
from core.test_people import people, shadow_only, signed_in


@people("owner-a", "owner-b")
class QuotaTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['NAME'], 'test_ragdb')
        values = {'RAG_PHASE13_QUOTAS': '1', 'AI_PROVIDER': 'ollama', 'EMBEDDING_PROVIDER': 'ollama'}
        values.update({'RAG_QUOTA_' + n: str(d) for n, d, _ in q.RATES.values()})
        values.update({'RAG_QUOTA_' + n: str(d) for n, d in q.CAPS.items()})
        self.env = patch.dict(os.environ, values)
        self.env.start()
        self.addCleanup(self.env.stop)

    def request(self, view, path, owner='owner-a', method='GET', data=None, accept=None, **kwargs):
        factory = APIRequestFactory()
        extra = {'HTTP_ACCEPT': accept} if accept else {}
        req = getattr(factory, method.lower())(path, data=data, format='json', **extra)
        if owner is not None:
            force_authenticate(req, user=signed_in(owner))
        return view(req, **kwargs)

    def submit(self, owner='owner-a'):
        return self.request(generation_jobs, '/api/artifacts/jobs/', owner, 'POST',
                            {'prompt': 'Synthetic word report', 'provider': 'ollama', 'format': 'word'})

    def raw_request(self, path, owner='owner-a', data=None):
        return SimpleNamespace(path_info=path, method='POST', user=signed_in(owner), data=data or {})

    def thread(self, fn):
        try:
            self.assertEqual(connection.settings_dict['NAME'], 'test_ragdb')
            return fn()
        finally:
            connections.close_all()

    def test_generation_activity_includes_older_active_job(self):
        old = GenerationJob.objects.create(owner_sub='owner-a', prompt='synthetic', provider='ollama', output_format='word', status='queued')
        GenerationJob.objects.bulk_create([GenerationJob(owner_sub='owner-a', prompt='synthetic', provider='ollama', output_format='word', status='completed') for _ in range(31)])
        response = self.request(generation_jobs, '/api/artifacts/jobs/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['jobs']), 30)
        self.assertNotIn(old.pk, [row['id'] for row in response.data['jobs']])
        self.assertIs(response.data['has_active_jobs'], True)

    def test_generation_activity_excludes_other_owner_and_internal_exports(self):
        GenerationJob.objects.create(owner_sub='owner-b', prompt='synthetic', provider='ollama', output_format='word', status='queued')
        GenerationJob.objects.create(owner_sub='owner-a', prompt='synthetic', provider='workflow_export', output_format='word', status='queued')
        response = self.request(generation_jobs, '/api/artifacts/jobs/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['jobs'], [])
        self.assertIs(response.data['has_active_jobs'], False)

    def test_disabled_keeps_existing_behavior(self):
        with patch.dict(os.environ, {'RAG_PHASE13_QUOTAS': '0'}):
            for _ in range(3):
                self.assertEqual(self.request(me, '/api/auth/me/').status_code, 200)
        self.assertFalse(QuotaCounter.objects.exists())

    def test_unauthenticated_and_health_do_not_consume(self):
        self.assertEqual(self.request(me, '/api/auth/me/', owner=None).status_code, 401)
        self.assertEqual(self.request(health, '/api/health/', owner=None).status_code, 200)
        self.assertFalse(QuotaCounter.objects.exists())

    def test_rate_limit_and_owner_isolation(self):
        with patch.dict(os.environ, {'RAG_QUOTA_GENERAL_PER_MINUTE': '2'}):
            for _ in range(2):
                self.assertEqual(self.request(me, '/api/auth/me/').status_code, 200)
            blocked = self.request(me, '/api/auth/me/')
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked['Retry-After'], '60')
            self.assertEqual(self.request(me, '/api/auth/me/', 'owner-b').status_code, 200)
        self.assertEqual(QuotaCounter.objects.get(owner_key=q.owner_key('owner-a'), scope='general').hits, 2)
        self.assertFalse(QuotaCounter.objects.filter(owner_key='owner-a').exists())

    def test_invalid_identity_rejected(self):
        self.assertEqual(self.request(me, '/api/auth/me/', 'bad\nidentity').status_code, 403)
        self.assertFalse(QuotaCounter.objects.exists())

    def test_counter_rollover_and_future_window(self):
        key = q.owner_key('owner-a')
        with patch.dict(os.environ, {'RAG_QUOTA_CHAT_PER_MINUTE': '1'}):
            self.assertEqual(q.consume(key, 'chat'), 1)
            with self.assertRaises(Throttled):
                q.consume(key, 'chat')
            QuotaCounter.objects.update(window_start=F('window_start')-60)
            self.assertEqual(q.consume(key, 'chat'), 1)
            QuotaCounter.objects.update(window_start=F('window_start')+600)
            with self.assertRaises(Throttled):
                q.consume(key, 'chat')

    def test_atomic_parallel_counter(self):
        key = q.owner_key('owner-a')
        def attempt():
            try:
                q.consume(key, 'paid')
                return True
            except Throttled:
                return False
        with patch.dict(os.environ, {'RAG_QUOTA_PAID_PER_DAY': '4'}):
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(lambda _: self.thread(attempt), range(12)))
        self.assertEqual(sum(results), 4)
        self.assertEqual(QuotaCounter.objects.get(owner_key=key, scope='paid').hits, 4)

    @shadow_only
    def test_fail_closed_without_leaking_database_error(self):
        with patch('core.quotas.connection.cursor', side_effect=OperationalError('private connection details')):
            response = self.request(me, '/api/auth/me/')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private', str(response.data))

    def test_invalid_configuration_fails_closed(self):
        with patch.dict(os.environ, {'RAG_QUOTA_GENERAL_PER_MINUTE': '0'}):
            self.assertEqual(self.request(me, '/api/auth/me/').status_code, 503)
        with patch.dict(os.environ, {'RAG_PHASE13_QUOTAS': 'wrong'}):
            self.assertEqual(self.request(me, '/api/auth/me/').status_code, 503)

    def test_stream_rejection_json_and_retry_header(self):
        with patch.dict(os.environ, {'RAG_QUOTA_STREAM_PER_MINUTE': '1'}):
            q.consume(q.owner_key('owner-a'), 'stream')
            response = self.request(ask_stream, '/api/chat/ask-stream/', method='POST', data={'question': 'Synthetic question'}, accept='text/event-stream')
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response['Retry-After'], '60')
            response.render()
            self.assertEqual(response['Content-Type'], 'application/json')
            self.assertIn('detail', json.loads(response.content))

    def test_parallel_generation_cap(self):
        with patch.dict(os.environ, {'RAG_QUOTA_GENERATION_ACTIVE': '2', 'RAG_QUOTA_GENERATION_PER_MINUTE': '30'}):
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(lambda _: self.thread(lambda: self.submit().status_code), range(6)))
        self.assertEqual(results.count(202), 2)
        self.assertEqual(results.count(429), 4)
        self.assertEqual(GenerationJob.objects.count(), 2)

    def test_global_generation_cap(self):
        with patch.dict(os.environ, {'RAG_QUOTA_GENERATION_GLOBAL_ACTIVE': '2'}):
            self.assertEqual(self.submit('owner-a').status_code, 202)
            self.assertEqual(self.submit('owner-b').status_code, 202)
            self.assertEqual(self.submit('owner-c').status_code, 429)
        self.assertEqual(GenerationJob.objects.count(), 2)

    def test_cancel_at_rate_limit_releases_active_slot(self):
        with patch.dict(os.environ, {'RAG_QUOTA_GENERATION_ACTIVE': '1', 'RAG_QUOTA_GENERAL_PER_MINUTE': '1'}):
            first = self.submit()
            self.assertEqual(first.status_code, 202)
            self.assertEqual(self.submit().status_code, 429)
            pk = first.data['job']['id']
            self.assertEqual(self.request(generation_job_detail, f'/api/artifacts/jobs/{pk}/', 'owner-b', 'DELETE', pk=pk).status_code, 404)
            cancelled = self.request(generation_job_detail, f'/api/artifacts/jobs/{pk}/', method='DELETE', pk=pk)
            self.assertEqual(cancelled.status_code, 200)
            self.assertEqual(cancelled.data['job']['status'], 'cancelled')
        with patch.dict(os.environ, {'RAG_QUOTA_GENERATION_ACTIVE': '1'}):
            self.assertEqual(self.submit().status_code, 202)

    def test_worker_bypass_is_internal_and_resets(self):
        request = self.raw_request('/api/artifacts/', data={'provider': 'openai'})
        throttle = q.OwnerQuotaThrottle()
        with self.assertRaises(RuntimeError):
            with q.trusted_generation_execution():
                self.assertTrue(throttle.allow_request(request, None))
                self.assertFalse(QuotaCounter.objects.exists())
                raise RuntimeError('synthetic')
        self.assertTrue(throttle.allow_request(request, None))
        self.assertTrue(QuotaCounter.objects.filter(scope='paid').exists())

    def test_paid_admission_owner_and_global(self):
        throttle = q.OwnerQuotaThrottle()
        with patch.dict(os.environ, {'RAG_QUOTA_PAID_PER_DAY': '1', 'RAG_QUOTA_PAID_GLOBAL_PER_DAY': '2'}):
            for owner in ('owner-a', 'owner-b'):
                self.assertTrue(throttle.allow_request(self.raw_request('/api/artifacts/jobs/', owner, {'provider': 'openai'}), None))
            for owner in ('owner-a', 'owner-c'):
                with self.assertRaises(Throttled):
                    throttle.allow_request(self.raw_request('/api/artifacts/jobs/', owner, {'provider': 'openai'}), None)
            self.assertTrue(throttle.allow_request(self.raw_request('/api/artifacts/jobs/', 'owner-c', {'provider': 'ollama'}), None))
        self.assertEqual(QuotaCounter.objects.get(owner_key=q.GLOBAL_KEY, scope='paid_global').hits, 2)

    def test_legacy_provider_defaults_not_client_override(self):
        with patch.dict(os.environ, {'AI_PROVIDER': 'openai'}):
            self.assertTrue(q.paid_admission(self.raw_request('/api/chat/ask/', data={'provider': 'ollama'}), '/api/chat/ask/'))
        with patch.dict(os.environ, {'EMBEDDING_PROVIDER': 'openai'}):
            self.assertTrue(q.paid_admission(self.raw_request('/api/knowledge/documents/'), '/api/knowledge/documents/'))

    def test_ingestion_cap_and_processing_delete(self):
        doc = KnowledgeDocument.objects.create(owner_sub='owner-a', filename='synthetic.txt', file='synthetic.txt', byte_size=100)
        with patch.dict(os.environ, {'RAG_QUOTA_INGESTION_ACTIVE': '1'}):
            with self.assertRaises(Throttled):
                with transaction.atomic():
                    q.check_ingestion('owner-a', 100)
            with transaction.atomic():
                q.check_ingestion('owner-b', 100)
        result = self.request(document_detail, f'/api/knowledge/documents/{doc.pk}/', method='DELETE', pk=doc.pk)
        self.assertEqual(result.status_code, 409)
        self.assertTrue(KnowledgeDocument.objects.filter(pk=doc.pk).exists())

    def test_storage_cap(self):
        KnowledgeDocument.objects.create(owner_sub='owner-a', filename='synthetic.txt', file='synthetic.txt', byte_size=900*1024, status='ready')
        with patch.dict(os.environ, {'RAG_QUOTA_DOCUMENT_MIB': '1'}):
            with self.assertRaises(q.StorageQuotaExceeded):
                with transaction.atomic():
                    q.check_ingestion('owner-a', 200*1024)
            with transaction.atomic():
                q.check_ingestion('owner-b', 200*1024)
        with patch.dict(os.environ, {'RAG_QUOTA_DOCUMENT_COUNT': '1'}):
            with self.assertRaises(q.StorageQuotaExceeded):
                with transaction.atomic():
                    q.check_ingestion('owner-a', 1)

    def test_session_slots_owner_global_and_release(self):
        first = q.acquire_slots('chat', 'owner-a', 1, 2)
        self.addCleanup(first.close)
        with self.assertRaises(Throttled):
            q.acquire_slots('chat', 'owner-a', 1, 2)
        second = q.acquire_slots('chat', 'owner-b', 1, 2)
        self.addCleanup(second.close)
        with self.assertRaises(Throttled):
            q.acquire_slots('chat', 'owner-c', 1, 2)
        first.close()
        third = q.acquire_slots('chat', 'owner-c', 1, 2)
        third.close()

    def test_stream_slots_release_on_close_and_exhaustion(self):
        @q.limit_inflight('chat', 'CHAT_ACTIVE', 'CHAT_GLOBAL_ACTIVE')
        def stream(request):
            return StreamingHttpResponse(iter([b'first', b'second']))
        req = self.raw_request('/api/chat/ask-stream/')
        with patch.dict(os.environ, {'RAG_QUOTA_CHAT_ACTIVE': '1', 'RAG_QUOTA_CHAT_GLOBAL_ACTIVE': '1'}):
            response = stream(req)
            self.addCleanup(response.close)
            with self.assertRaises(Throttled):
                stream(req)
            response.close()  # client disconnect before first token
            again = stream(req)
            self.addCleanup(again.close)
            self.assertEqual(list(again.streaming_content), [b'first', b'second'])
            final = stream(req)
            final.close()

    def test_agent_existing_cap_and_retry_header(self):
        for expected in (202, 202, 429):
            response = self.request(runs, '/api/chat/agent-runs/', method='POST', data={'objective': 'Calculate 2+2', 'request_id': str(uuid4())})
            self.assertEqual(response.status_code, expected)
        self.assertEqual(response['Retry-After'], '10')

    def test_prune_only_stale_counters(self):
        q.consume(q.owner_key('owner-a'), 'general')
        q.consume(q.owner_key('owner-b'), 'paid')
        QuotaCounter.objects.filter(owner_key=q.owner_key('owner-a')).update(updated_at=timezone.now()-timedelta(days=8))
        self.assertEqual(prune_old_counters(), 1)
        self.assertTrue(QuotaCounter.objects.filter(owner_key=q.owner_key('owner-b')).exists())

    def test_sync_slots_close_on_exception_and_skip_get(self):
        @q.limit_inflight('generation_sync', 'SYNC_GENERATION_ACTIVE', 'SYNC_GENERATION_GLOBAL_ACTIVE')
        def failing(request):
            raise RuntimeError('synthetic')
        req = self.raw_request('/api/artifacts/')
        with self.assertRaises(RuntimeError):
            failing(req)
        held = q.acquire_slots('generation_sync', 'owner-a', 1, 1)
        self.addCleanup(held.close)
        req.method = 'GET'
        with self.assertRaises(RuntimeError):
            failing(req)  # no second lock required for read paths
        held.close()

    def test_request_body_cannot_choose_counter_identity(self):
        req = self.raw_request('/api/artifacts/jobs/', data={'owner_sub': 'owner-b', 'provider': 'ollama'})
        self.assertTrue(q.OwnerQuotaThrottle().allow_request(req, None))
        self.assertTrue(QuotaCounter.objects.filter(owner_key=q.owner_key('owner-a')).exists())
        self.assertFalse(QuotaCounter.objects.filter(owner_key=q.owner_key('owner-b')).exists())

    def test_accepted_worker_job_does_not_consume_again(self):
        from tempfile import TemporaryDirectory
        from django.test import override_settings
        from artifacts.management.commands import generation_worker
        from artifacts.models import GeneratedArtifact
        from artifacts.views import artifacts
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            with patch.dict(os.environ, {'RAG_QUOTA_GENERAL_PER_MINUTE': '1'}):
                response = self.submit()
                self.assertEqual(response.status_code, 202)
                pk = response.data['job']['id']
                blocked = self.request(artifacts, '/api/artifacts/', method='POST',
                                       data={'prompt':'Synthetic word report','provider':'ollama','format':'word'})
                self.assertEqual(blocked.status_code, 429)
                GenerationJob.objects.filter(pk=pk).update(status='running')
                with patch('artifacts.views.create_artifact', return_value=('word', b'synthetic fixture')) as model:
                    generation_worker.process_job(pk)
                model.assert_called_once()
                job = GenerationJob.objects.get(pk=pk)
                self.assertEqual(job.status, 'completed')
                self.assertTrue(GeneratedArtifact.objects.filter(pk=job.artifact_id, owner_sub='owner-a').exists())
                self.assertEqual(QuotaCounter.objects.get(owner_key=q.owner_key('owner-a'), scope='general').hits, 1)
                self.assertEqual(QuotaCounter.objects.get(owner_key=q.owner_key('owner-a'), scope='generation').hits, 1)

    def test_upload_storage_cap_before_file_creation(self):
        from tempfile import TemporaryDirectory
        from django.test import override_settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        from knowledge.views import documents
        def submit_upload(name, content):
            req = APIRequestFactory().post('/api/knowledge/documents/',
                {'file': SimpleUploadedFile(name, content, content_type='text/plain')}, format='multipart')
            force_authenticate(req, user=signed_in('owner-a'))
            return documents(req)
        def fake_ingest(doc, binary):
            doc.status = 'ready'
            doc.save(update_fields=['status'])
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            with patch.dict(os.environ, {'RAG_QUOTA_DOCUMENT_COUNT':'1'}), patch('knowledge.views.ingest_document', side_effect=fake_ingest) as ingest:
                self.assertEqual(submit_upload('a.txt', b'synthetic first').status_code, 201)
                response = submit_upload('b.txt', b'synthetic second')
                self.assertEqual(response.status_code, 429)
                self.assertNotIn('Retry-After', response)
                ingest.assert_called_once()
                self.assertEqual(KnowledgeDocument.objects.count(), 1)
