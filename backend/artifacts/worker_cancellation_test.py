"""Regression tests for generation job cancellation."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.core.files.base import ContentFile
from django.test import TransactionTestCase
from django.utils import timezone

from rest_framework.test import APIRequestFactory, force_authenticate

from artifacts.jobs import GenerationJob, GenerationJobInput
from artifacts.job_views import generation_job_detail
from core.test_people import USER, people


@people("synthetic-job-owner")
class WorkerCancellationTests(TransactionTestCase):

    def setUp(self):
        self.factory = APIRequestFactory()
        self.owner = "synthetic-job-owner"

        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)

        media_settings = self.settings(MEDIA_ROOT=self.media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

    def make_job(self, status="queued", **kwargs):
        values = {
            "owner_sub": self.owner,
            "prompt": "Synthetic generation test",
            "provider": "ollama",
            "output_format": "word",
            "status": status,
        }
        values.update(kwargs)
        return GenerationJob.objects.create(**values)

    def cancel(self, job, owner=None):
        identity = SimpleNamespace(
            sub=owner or self.owner,
            is_authenticated=True, roles=[USER],
            is_active=True,
        )

        request = self.factory.delete(
            f"/api/artifacts/jobs/{job.pk}/"
        )

        force_authenticate(request, user=identity)

        return generation_job_detail(request, pk=job.pk)

    def make_upload(self, job):
        upload = GenerationJobInput(
            job=job,
            filename="synthetic.txt",
        )

        upload.file.save(
            "synthetic.txt",
            ContentFile(b"Synthetic reference"),
            save=True,
        )

        return upload

    def test_queued_job_cancelled_immediately(self):
        job = self.make_job()
        response = self.cancel(job)

        self.assertEqual(response.status_code, 200)

        job.refresh_from_db()

        self.assertEqual(job.status, "cancelled")
        self.assertTrue(job.cancel_requested)
        self.assertEqual(job.stage, "Cancelled")
        self.assertIsNotNone(job.finished_at)

    def test_running_job_preserves_execution_state(self):
        job = self.make_job(
            status="running",
            stage="Generating document",
            percent=45,
            started_at=timezone.now(),
        )

        response = self.cancel(job)

        self.assertEqual(response.status_code, 200)

        job.refresh_from_db()

        self.assertTrue(job.cancel_requested)
        self.assertEqual(job.status, "running")
        self.assertEqual(job.stage, "Generating document")
        self.assertEqual(job.percent, 45)
        self.assertIsNone(job.finished_at)

    def test_completed_job_preserved(self):
        job = self.make_job(
            status="completed",
            stage="Completed",
            artifact_id=501,
            percent=100,
            finished_at=timezone.now(),
        )

        response = self.cancel(job)

        self.assertEqual(response.status_code, 200)

        job.refresh_from_db()

        self.assertEqual(job.status, "completed")
        self.assertEqual(job.artifact_id, 501)
        self.assertEqual(job.percent, 100)
        self.assertFalse(job.cancel_requested)

    def test_failed_job_preserved(self):
        job = self.make_job(
            status="failed",
            error="Synthetic provider failure",
            finished_at=timezone.now(),
        )

        response = self.cancel(job)

        self.assertEqual(response.status_code, 200)

        job.refresh_from_db()

        self.assertEqual(job.status, "failed")
        self.assertEqual(job.error, "Synthetic provider failure")
        self.assertFalse(job.cancel_requested)

    def test_repeated_cancellation_is_idempotent(self):
        job = self.make_job()

        first = self.cancel(job)
        self.assertEqual(first.status_code, 200)

        job.refresh_from_db()
        finished_at = job.finished_at

        second = self.cancel(job)
        self.assertEqual(second.status_code, 200)

        job.refresh_from_db()

        self.assertEqual(job.status, "cancelled")
        self.assertTrue(job.cancel_requested)
        self.assertEqual(job.finished_at, finished_at)

    def test_cross_owner_cancellation_rejected(self):
        job = self.make_job(owner_sub="different-owner")

        response = self.cancel(job)

        self.assertEqual(response.status_code, 404)

        job.refresh_from_db()

        self.assertEqual(job.status, "queued")
        self.assertFalse(job.cancel_requested)

    def test_queued_cancellation_removes_inputs(self):
        job = self.make_job()
        upload = self.make_upload(job)

        physical_path = Path(upload.file.path)

        self.assertTrue(physical_path.exists())

        response = self.cancel(job)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(job.uploads.exists())
        self.assertFalse(physical_path.exists())

    def test_running_cancellation_retains_inputs(self):
        job = self.make_job(status="running")
        upload = self.make_upload(job)

        physical_path = Path(upload.file.path)

        self.assertTrue(physical_path.exists())

        response = self.cancel(job)

        self.assertEqual(response.status_code, 200)

        job.refresh_from_db()

        self.assertEqual(job.status, "running")
        self.assertTrue(job.cancel_requested)
        self.assertEqual(job.uploads.count(), 1)
        self.assertTrue(physical_path.exists())
