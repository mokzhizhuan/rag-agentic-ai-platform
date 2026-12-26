"""DB-backed job worker. Run separately from the Django web server.

Both polling and Celery use the same PostgreSQL admission lock. Run one
supervised execution mode; uncertain provider calls are never replayed.
"""
import logging
import os
import time
from types import SimpleNamespace
from django.core.management.base import BaseCommand, CommandError
from core.background_lock import GenerationBusy, generation_lock
from core.operational_log import correlation
from core.quotas import trusted_generation_execution
from django.db import close_old_connections, transaction
from django.utils import timezone
from django.test.client import RequestFactory
from rest_framework.test import APIRequestFactory, force_authenticate
from artifacts.jobs import GenerationJob
from artifacts.progress import bind_progress, reset_progress  # PHASE77_SECTION_PROGRESS_V1
from artifacts.views import artifacts as create_artifact_endpoint

log = logging.getLogger(__name__)


def _cleanup(job):
    for attached in list(job.uploads.all()):
        attached.file.delete(save=False)
        attached.delete()


def _update(job_id, **values):
    GenerationJob.objects.filter(pk=job_id, status="running").update(**values)


def process_job(job_id):
    job = GenerationJob.objects.get(pk=job_id)
    if job.status != "running":
        return
    from enterprise_workflows import artifact_execution
    if artifact_execution.is_workflow_job(job):
        artifact_execution.process_job(job_id); return
    if job.cancel_requested:
        _update(job_id, status='cancelled',stage='Cancelled',finished_at=timezone.now());_cleanup(job);return
    # Real measured phase: validation/persistence completes only AFTER synchronous generator returns.
    _update(
        job_id,
        stage=f"Generating with {job.provider}...",
        percent=10,
    )
    try:
        allowed = {'filename', 'reference_handling', 'reference_controls', 'character_lock', 'character_id', 'duration', 'conversation_id'}
        if type(job.parameters) is not dict or set(job.parameters) - allowed:
            raise ValueError('Invalid generation job parameters.')
        params={**job.parameters,'prompt':job.prompt,'provider':job.provider,'format':job.output_format}
        from django.core.files.uploadedfile import SimpleUploadedFile
        files=[]
        for attachment in job.uploads.all():
            with attachment.file.open('rb') as handle:
                content=handle.read(20*1024*1024+1)
            if len(content)>20*1024*1024:
                raise ValueError('Uploaded reference too large')
            files.append(SimpleUploadedFile(attachment.filename,content))
        if files:
            params['files']=files
        factory=APIRequestFactory()
        req=factory.post('/api/artifacts/', data=params, format='multipart')
        identity=SimpleNamespace(sub=job.owner_sub,is_authenticated=True,is_active=True)
        force_authenticate(req,user=identity)
        def on_progress(stage, percent):
            # Save actual milestones, never mark complete until artifact persistence.
            GenerationJob.objects.filter(pk=job_id, status='running').update(
                stage=stage, percent=percent
            )
            log.info('Job #%s [%s%%] %s', job_id, percent, stage)
        progress_token = bind_progress(on_progress)
        try:
            with trusted_generation_execution():
                result=create_artifact_endpoint(req)
        finally:
            reset_progress(progress_token)
        # Existing authenticated API owns all generation, formats, references, and save logic.
        if result.status_code != 201:
            message=str(result.data.get('detail', result.data)) if hasattr(result,'data') else 'Generation error'
            _update(job_id,status='failed',stage='Failed',error=message[:4000],finished_at=timezone.now());return
        artifact_id=result.data['artifact']['id']
        _update(job_id,status='completed',stage='Completed — file saved',percent=100,artifact_id=artifact_id,finished_at=timezone.now())
    except Exception as exc:
        log.warning('Generation job %s failed',job_id)
        _update(job_id,status='failed',stage='Failed',error='Generation failed.',finished_at=timezone.now())
    finally:
        job.refresh_from_db()
        if job.cancel_requested and job.status == 'completed':
            # Generation cannot interrupt in-flight provider requests.
            # A completed file is retained; cancellation is best effort.
            pass
        _cleanup(job)



def process_one():
    """Claim at most one job under the same lock for every execution mode.

    Only a lock holder may recover uncertain running jobs. Never requeue them:
    an external provider might already have performed or billed the request.
    """
    with generation_lock():
        with transaction.atomic():
            GenerationJob.objects.filter(status='running').update(
                status='failed', stage='Interrupted by worker restart',
                error='Worker interrupted before generation completed.',
                finished_at=timezone.now(),
            )
            job = (GenerationJob.objects.select_for_update(skip_locked=True)
                   .filter(status='queued', cancel_requested=False).order_by('id').first())
            if job is None:
                return False
            job.status = 'running'
            job.stage = 'Preparing request'
            job.percent = 5
            job.started_at = timezone.now()
            job.save(update_fields=['status', 'stage', 'percent', 'started_at'])
            job_id = job.pk
        from enterprise_workflows.models import WorkflowArtifact
        with correlation(job.trace):
            if WorkflowArtifact.objects.filter(job_id=job_id).exists():
                from enterprise_workflows.artifact_execution import process_job as export_job
                export_job(job_id)
            else:
                process_job(job_id)
        return True


class Command(BaseCommand):
    help = 'Run the DB-backed artifact generation polling worker'

    def handle(self, *args, **kwargs):
        if os.getenv('RAG_TASK_EXECUTION_MODE', 'polling') != 'polling':
            raise CommandError('Polling worker disabled in this execution mode.')
        self.stdout.write('Artifact generation worker started')
        while True:
            close_old_connections()
            try:
                worked = process_one()
            except GenerationBusy:
                worked = False
            finally:
                close_old_connections()
            if not worked:
                time.sleep(2)
