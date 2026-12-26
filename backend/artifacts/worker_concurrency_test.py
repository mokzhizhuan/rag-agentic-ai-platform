"""PostgreSQL concurrency tests for job claim versus cancellation."""
import time
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from types import SimpleNamespace

from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from artifacts.jobs import GenerationJob
from artifacts.job_views import generation_job_detail
from core.test_people import USER, people


@people()
class WorkerConcurrencyTests(TransactionTestCase):
    owner = 'synthetic-concurrency-owner'

    def setUp(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['NAME'], 'test_ragdb')
        self.job = GenerationJob.objects.create(
            owner_sub=self.owner, prompt='Synthetic concurrency test',
            provider='ollama', output_format='word',
        )

    def cancel(self, pk):
        request = APIRequestFactory().delete(f'/api/artifacts/jobs/{pk}/')
        force_authenticate(request, user=SimpleNamespace(
            sub=self.owner, is_authenticated=True, roles=[USER], is_active=True,
        ))
        response = generation_job_detail(request, pk=pk)
        return response.status_code, response.data['job']

    def claim(self):
        # Mirrors the current Command.handle() claim transaction.
        with transaction.atomic():
            job = (GenerationJob.objects.select_for_update(skip_locked=True)
                   .filter(status='queued', cancel_requested=False)
                   .order_by('id').first())
            if job is None:
                return None
            job.status = 'running'
            job.stage = 'Preparing request'
            job.percent = 5
            job.started_at = timezone.now()
            job.save(update_fields=['status', 'stage', 'percent', 'started_at'])
            return job.pk

    def in_thread(self, fn, pids=None):
        try:
            if connection.settings_dict['NAME'] != 'test_ragdb':
                raise AssertionError('Unexpected database in test thread')
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute("SET statement_timeout = '15s'")
                cursor.execute('SELECT pg_backend_pid()')
                pid = cursor.fetchone()[0]
            if pids is not None:
                pids.put(pid)
            return fn()
        finally:
            connections.close_all()

    def wait_for_block(self, blocked_pid):
        deadline = time.monotonic() + 5
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_backend_pid()')
            blocker_pid = cursor.fetchone()[0]
            while time.monotonic() < deadline:
                cursor.execute('SELECT pg_blocking_pids(%s)', [blocked_pid])
                if blocker_pid in cursor.fetchone()[0]:
                    return
                time.sleep(0.025)
        self.fail('Cancellation did not wait for the claim transaction lock')

    def test_claim_first_cancellation_preserves_running_state(self):
        pids = Queue()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.assertEqual(self.claim(), self.job.pk)
                future = pool.submit(self.in_thread, lambda: self.cancel(self.job.pk), pids)
                self.wait_for_block(pids.get(timeout=5))
            status, record = future.result(timeout=15)
        self.assertEqual(status, 200)
        self.assertEqual(record['status'], 'running')
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, 'running')
        self.assertEqual(self.job.stage, 'Preparing request')
        self.assertEqual(self.job.percent, 5)
        self.assertTrue(self.job.cancel_requested)
        self.assertIsNotNone(self.job.started_at)
        self.assertIsNone(self.job.finished_at)

    def test_cancellation_first_worker_skips_locked_and_cancelled_job(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                status, record = self.cancel(self.job.pk)
                self.assertEqual(status, 200)
                self.assertEqual(record['status'], 'cancelled')
                future = pool.submit(self.in_thread, self.claim)
                self.assertIsNone(future.result(timeout=5))
            future = pool.submit(self.in_thread, self.claim)
            self.assertIsNone(future.result(timeout=5))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, 'cancelled')
        self.assertTrue(self.job.cancel_requested)
        self.assertIsNone(self.job.started_at)
        self.assertIsNotNone(self.job.finished_at)
