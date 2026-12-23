
"""Regression tests for the existing generation worker."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from rest_framework.response import Response

from artifacts.management.commands import generation_worker as worker
from artifacts.progress import report_progress


class GenerationWorkerRegressionTests(SimpleTestCase):

    def setUp(self):
        self.job = MagicMock()

        self.job.id = 101
        self.job.owner_sub = "synthetic-worker-owner"
        self.job.provider = "ollama"
        self.job.prompt = "Generate a synthetic test document."
        self.job.output_format = "word"
        self.job.parameters = {}
        self.job.status = "running"
        self.job.cancel_requested = False
        self.job.uploads.all.return_value = []

        lookup = patch.object(
            worker.GenerationJob.objects,
            "get",
            return_value=self.job,
        )

        lookup.start()
        self.addCleanup(lookup.stop)

        update = patch.object(worker, "_update")
        self.update = update.start()
        self.addCleanup(update.stop)

        cleanup = patch.object(worker, "_cleanup")
        self.cleanup = cleanup.start()
        self.addCleanup(cleanup.stop)

        endpoint = patch.object(
            worker,
            "create_artifact_endpoint",
        )

        self.endpoint = endpoint.start()
        self.addCleanup(endpoint.stop)

    def final_update(self):
        return self.update.call_args.kwargs

    # WK-001
    def test_successful_generation(self):
        self.endpoint.return_value = Response(
            {"artifact": {"id": 501}},
            status=201,
        )

        worker.process_job(self.job.id)

        self.endpoint.assert_called_once()

        values = self.final_update()

        self.assertEqual(values["status"], "completed")
        self.assertEqual(values["percent"], 100)
        self.assertEqual(values["artifact_id"], 501)
        self.assertIn("finished_at", values)

        self.cleanup.assert_called_once_with(self.job)

    # WK-002
    def test_cancelled_before_generation(self):
        self.job.cancel_requested = True

        worker.process_job(self.job.id)

        self.endpoint.assert_not_called()

        values = self.final_update()

        self.assertEqual(values["status"], "cancelled")
        self.assertIn("finished_at", values)

        self.cleanup.assert_called_once_with(self.job)

    # WK-003
    def test_endpoint_rejection_marks_job_failed(self):
        self.endpoint.return_value = Response(
            {"detail": "Synthetic validation failure"},
            status=400,
        )

        worker.process_job(self.job.id)

        values = self.final_update()

        self.assertEqual(values["status"], "failed")
        self.assertEqual(
            values["error"],
            "Synthetic validation failure",
        )

        self.cleanup.assert_called_once_with(self.job)

    # WK-004
    def test_generation_exception_marks_job_failed(self):
        self.endpoint.side_effect = RuntimeError(
            "Synthetic provider failure"
        )

        with self.assertLogs(
            worker.log,
            level="WARNING",
        ) as logs:
            worker.process_job(self.job.id)

        values = self.final_update()

        self.assertEqual(values["status"], "failed")

        self.assertEqual(
            values["error"],
            "Generation failed.",
        )

        self.assertNotIn(
            "Synthetic provider failure",
            str(logs.output),
        )

        self.cleanup.assert_called_once_with(self.job)

    # WK-005
    def test_missing_artifact_id_marks_job_failed(self):
        self.endpoint.return_value = Response(
            {"artifact": {}},
            status=201,
        )

        with self.assertLogs(
            worker.log,
            level="WARNING",
        ) as logs:
            worker.process_job(self.job.id)

        self.assertEqual(
            self.final_update()["status"],
            "failed",
        )

        self.cleanup.assert_called_once_with(self.job)

    # WK-006
    def test_worker_preserves_authenticated_owner(self):
        self.endpoint.return_value = Response(
            {"artifact": {"id": 501}},
            status=201,
        )

        worker.process_job(self.job.id)

        request = self.endpoint.call_args.args[0]

        identity = request._force_auth_user

        self.assertEqual(
            identity.sub,
            self.job.owner_sub,
        )

        self.assertTrue(identity.is_authenticated)

    # WK-007
    def test_progress_callback_updates_running_job(self):

        def generate(request):
            report_progress("Preparing document", 45)

            return Response(
                {"artifact": {"id": 501}},
                status=201,
            )

        self.endpoint.side_effect = generate

        with patch.object(
            worker.GenerationJob.objects,
            "filter",
        ) as queryset:

            worker.process_job(self.job.id)

            queryset.assert_called_once_with(
                pk=self.job.id,
                status="running",
            )

            queryset.return_value.update.assert_called_once_with(
                stage="Preparing document",
                percent=45,
            )

            # The worker must remove its progress callback.
            report_progress("After generation", 70)

            queryset.return_value.update.assert_called_once()

    # WK-008
    def test_late_cancellation_preserves_completed_artifact(self):

        def generate(request):
            self.job.cancel_requested = True
            self.job.status = "completed"

            return Response(
                {"artifact": {"id": 501}},
                status=201,
            )

        self.endpoint.side_effect = generate

        worker.process_job(self.job.id)

        values = self.final_update()

        self.assertEqual(values["status"], "completed")
        self.assertEqual(values["artifact_id"], 501)

        self.cleanup.assert_called_once_with(self.job)
