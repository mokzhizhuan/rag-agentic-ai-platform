"""Deterministic tests: no real broker, provider requests or live DB records."""
import os
from uuid import uuid4
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from billiard.exceptions import SoftTimeLimitExceeded

from config.celery_app import app
from core.background_lock import generation_lock
from core.background_tasks import generation_tick, agent_tick, workflow_tick, evaluation_tick, source_sync_tick
from artifacts.jobs import GenerationJob
from artifacts.job_views import generation_job_detail
from artifacts.management.commands import generation_worker
from chat.durable_models import AgentRun
from chat import durable_execution
from ai_frameworks.langgraph_agent.advanced.admission import locked_advanced_run
from ai_frameworks.langgraph_agent.advanced.controller import Controller
from core.test_people import people, signed_in


class TaskConfigTests(SimpleTestCase):
    def test_disposable_json_ticks(self):
        self.assertEqual(app.conf.broker_url, 'redis://redis-broker:6379/0')
        self.assertIsNone(app.conf.result_backend)
        self.assertEqual(app.conf.accept_content, ['json'])
        self.assertEqual(app.conf.task_serializer, 'json')
        self.assertTrue(app.conf.task_ignore_result)
        self.assertFalse(app.conf.task_acks_late)
        self.assertFalse(app.conf.task_reject_on_worker_lost)
        self.assertFalse(app.conf.task_publish_retry)
        self.assertFalse(app.conf.worker_enable_remote_control)
        self.assertEqual(app.conf.worker_concurrency, 1)
        self.assertEqual(app.conf.worker_prefetch_multiplier, 1)
        self.assertTrue(app.conf.worker_disable_prefetch)
        self.assertEqual(app.conf.task_soft_time_limit, 840)
        self.assertEqual(app.conf.task_time_limit, 900)
        self.assertGreater(app.conf.broker_transport_options['visibility_timeout'], 900)
        self.assertEqual(set(app.conf.beat_schedule), {'generation-tick', 'agent-tick', 'workflow-tick', 'evaluation-tick', 'source-sync-tick'})
        for schedule in app.conf.beat_schedule.values():
            self.assertNotIn('args', schedule)
            self.assertNotIn('kwargs', schedule)
            self.assertEqual(schedule['options']['expires'], 6)
        self.assertEqual(generation_tick.max_retries, 0)
        self.assertEqual(agent_tick.max_retries, 0)
        self.assertEqual(workflow_tick.max_retries, 0)
        self.assertEqual(evaluation_tick.max_retries, 0)

    def test_tasks_disabled_in_polling_mode(self):
        with patch.dict(os.environ, {'RAG_TASK_EXECUTION_MODE': 'polling'}):
            for task in (generation_tick, agent_tick, workflow_tick, evaluation_tick, source_sync_tick):
                with self.assertRaises(RuntimeError):
                    task.run()

    def test_polling_commands_disabled_in_celery_mode(self):
        with patch.dict(os.environ, {'RAG_TASK_EXECUTION_MODE': 'celery'}):
            for command in ('generation_worker', 'agent_worker'):
                with self.assertRaises(CommandError):
                    call_command(command)

    def test_no_caller_supplied_job_or_owner(self):
        for task in (generation_tick, agent_tick, workflow_tick, evaluation_tick, source_sync_tick):
            with self.assertRaises(TypeError):
                task.run(owner='untrusted', job_id=123)


@people("synthetic-task-owner", "owner-a")
class TaskDatabaseTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['NAME'], 'test_ragdb')
        env = patch.dict(os.environ, {'RAG_TASK_EXECUTION_MODE': 'celery',
                                      'RAG_AGENT_TOOL_TRANSPORT': 'native',
                                      'RAG_AGENT_EMBED_CACHE': '0'})
        env.start()
        self.addCleanup(env.stop)

    def job(self, **kwargs):
        return GenerationJob.objects.create(**{
            'owner_sub': 'synthetic-task-owner', 'prompt': 'Synthetic task test',
            'provider': 'ollama', 'output_format': 'word', **kwargs,
        })

    def run_record(self, **kwargs):
        return AgentRun.objects.create(**{
            'owner_sub': 'synthetic-task-owner', 'objective': 'Calculate 2+2',
            'request_id': uuid4(), **kwargs,
        })

    def cancel_job(self, job, owner='synthetic-task-owner'):
        req = APIRequestFactory().delete('/api/artifacts/jobs/')
        force_authenticate(req, user=signed_in(owner))
        return generation_job_detail(req, job.pk)

    def test_generation_duplicate_tick_never_replays_completed_job(self):
        job = self.job()
        with patch.object(generation_worker, 'create_artifact_endpoint',
                          return_value=Response({'artifact': {'id': 123}}, status=201)) as endpoint:
            self.assertTrue(generation_tick.run())
            self.assertFalse(generation_tick.run())
            endpoint.assert_called_once()
            self.assertEqual(endpoint.call_args.args[0]._force_auth_user.sub, job.owner_sub)
        job.refresh_from_db()
        self.assertEqual(job.status, 'completed')
        self.assertEqual(job.artifact_id, 123)
        self.assertLessEqual(job.created_at, job.started_at)
        self.assertLessEqual(job.started_at, job.finished_at)

    def test_generation_lock_prevents_false_restart_recovery(self):
        job = self.job(status='running', started_at=timezone.now())
        with generation_lock():
            self.assertFalse(generation_tick.run())
            job.refresh_from_db()
            self.assertEqual(job.status, 'running')
        with patch.object(generation_worker, 'process_job') as process:
            self.assertFalse(generation_tick.run())
            process.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertIsNotNone(job.finished_at)
        self.assertFalse(generation_tick.run())

    def test_late_write_cannot_overwrite_recovered_failure(self):
        job = self.job(status='failed')
        generation_worker._update(job.pk, status='completed', artifact_id=123)
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertIsNone(job.artifact_id)
        with patch.object(generation_worker, 'create_artifact_endpoint') as endpoint:
            generation_worker.process_job(job.pk)
            endpoint.assert_not_called()

    def test_queued_cancel_and_cross_owner_denial(self):
        job = self.job()
        self.assertEqual(self.cancel_job(job, 'different-owner').status_code, 404)
        self.assertEqual(self.cancel_job(job).status_code, 200)
        with patch.object(generation_worker, 'create_artifact_endpoint') as endpoint:
            self.assertFalse(generation_tick.run())
            endpoint.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, 'cancelled')

    def test_running_generation_cancel_is_best_effort(self):
        job = self.job()
        def generate(_):
            self.assertEqual(self.cancel_job(job).status_code, 200)
            return Response({'artifact': {'id': 123}}, status=201)
        with patch.object(generation_worker, 'create_artifact_endpoint', side_effect=generate):
            self.assertTrue(generation_tick.run())
        job.refresh_from_db()
        self.assertTrue(job.cancel_requested)
        self.assertEqual(job.status, 'completed')
        self.assertEqual(job.artifact_id, 123)

    def test_soft_timeout_is_not_retried(self):
        job = self.job(provider='openai')  # mocked: no external/paid call
        with patch.object(generation_worker, 'create_artifact_endpoint',
                          side_effect=SoftTimeLimitExceeded()) as endpoint:
            self.assertTrue(generation_tick.run())
            self.assertFalse(generation_tick.run())
            endpoint.assert_called_once()
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertIsNotNone(job.finished_at)

    def test_agent_duplicate_delivery_preserves_completed_run(self):
        run = self.run_record()
        original_drive = durable_execution.drive
        def mocked_drive(pk):
            return original_drive(pk, lambda *a, **kw: Controller(
                *a, **kw, model=lambda s, purpose: '{"action":"final"}' if purpose == 'planning' else '4'))
        with patch.object(durable_execution, 'drive', side_effect=mocked_drive) as driver:
            self.assertTrue(agent_tick.run())
            self.assertFalse(agent_tick.run())
            driver.assert_called_once_with(run.pk)
        run.refresh_from_db()
        self.assertEqual(run.status, 'completed')
        self.assertEqual(run.answer, '4')
        self.assertEqual(run.checkpoint, {})
        self.assertEqual(run.events.filter(payload__status='running').count(), 1)

    def test_agent_busy_lock_and_uncertain_recovery(self):
        run = self.run_record(status='running', in_flight=True)
        with locked_advanced_run():
            self.assertFalse(agent_tick.run())
            run.refresh_from_db()
            self.assertEqual(run.status, 'running')
        with patch.object(durable_execution, 'drive') as driver:
            self.assertFalse(agent_tick.run())
            driver.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, 'interrupted')
        self.assertEqual(run.error_code, 'uncertain_execution')

    def test_agent_cancellation_before_tick(self):
        run = self.run_record()
        durable_execution.cancel_run(run.owner_sub, run.pk)
        with patch.object(durable_execution, 'drive') as driver:
            self.assertFalse(agent_tick.run())
            driver.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, 'cancelled')

    def test_agent_cancellation_during_model(self):
        run = self.run_record()
        original_drive = durable_execution.drive
        def model(state, purpose):
            durable_execution.cancel_run(run.owner_sub, run.pk)
            return '{"action":"final"}'
        def mocked_drive(pk):
            return original_drive(pk, lambda *a, **kw: Controller(*a, **kw, model=model))
        with patch.object(durable_execution, 'drive', side_effect=mocked_drive):
            self.assertTrue(agent_tick.run())
        run.refresh_from_db()
        self.assertEqual(run.status, 'cancelled')
        self.assertEqual(run.answer, '')
