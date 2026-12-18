"""Phase 7.7 job API; uses the existing artifact generator unchanged."""
import os
from django.utils import timezone
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .generator import (FORMAT_EXT, resolve_output_format, ArtifactGenerationError,
                        validate_provider_format)
from .naming import FilenameError, prompt_title, requested_filename, display_title
from django.db.models import OuterRef, Subquery
from .models import GeneratedArtifact
# Phase 7.7 queued generation (separate worker; existing synchronous API kept intact)
from django.core.files.base import ContentFile
from django.db import transaction
from .jobs import GenerationJob, GenerationJobInput
from core.quotas import check_generation
from config.text_providers import TEXT_PROVIDERS
from enterprise_workflows.artifact_execution import public_jobs

def _with_artifact_name(jobs):
    # Artifact IDs are plain integers, not foreign keys. Match BOTH ID and owner.
    # A correlated scalar subquery avoids per-job reads and outer-join locks.
    return jobs.annotate(completed_filename=Subquery(GeneratedArtifact.objects.filter(
        pk=OuterRef('artifact_id'), owner_sub=OuterRef('owner_sub')
    ).order_by().values('filename')[:1]))


def _job_record(job):
    params = getattr(job, 'parameters', {}) or {}
    prompt = getattr(job, 'prompt', '')
    filename = params.get('filename') if isinstance(params, dict) else None
    completed = getattr(job, 'completed_filename', None) if job.status == 'completed' else None
    title = completed or (filename if isinstance(filename, str) and filename else None) or requested_filename(prompt) or display_title(prompt_title(prompt))
    return {'id': job.id, 'title': title, 'status': job.status, 'stage': job.stage,
            'percent': max(0, min(100 if job.status == 'completed' else 99, job.percent)),
            'artifact_id': job.artifact_id, 'error': job.error,
            'cancel_requested': job.cancel_requested,
            'created_at': job.created_at.isoformat(),
            'started_at': job.started_at.isoformat() if job.started_at else None,
            'finished_at': job.finished_at.isoformat() if job.finished_at else None}

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def generation_jobs(request):
    owner = request.user.sub
    if request.method == 'GET':
        jobs = public_jobs(GenerationJob.objects.filter(owner_sub=owner))
        return Response({'jobs': [_job_record(x) for x in _with_artifact_name(jobs)[:30]],
                         'has_active_jobs': jobs.filter(status__in=('queued', 'running')).exists()})
    prompt = str(request.data.get('prompt','')).strip()
    provider = request.data.get('provider','')
    output_format = request.data.get('format','auto')
    if not 5 <= len(prompt) <= 2500 or provider not in TEXT_PROVIDERS or not isinstance(output_format, str) or output_format not in set(FORMAT_EXT)|{'auto','video','video_clip','video_reel'}:
        return Response({'detail':'Invalid prompt, provider or format.'},status=400)
    uploaded = request.FILES.getlist('files')
    if len(uploaded)>3 or any(f.size>20*1024*1024 for f in uploaded) or sum(f.size for f in uploaded)>45*1024*1024:
        return Response({'detail':'Attachments exceed the 3-file / 20 MiB each / 45 MiB total limit.'},status=413)
    try:
        output_format, filename = resolve_output_format(prompt, output_format, request.data.get('filename', ''))
        validate_provider_format(provider, output_format)
    except (FilenameError, ArtifactGenerationError) as exc:
        return Response({'detail': str(exc)}, status=400)
    params = {'filename': filename} if filename else {}
    for field in ('reference_handling','reference_controls','character_lock','character_id','duration','conversation_id'):
        value = request.data.get(field)
        if value is not None:
            params[field] = str(value)[:12000]
    # Record and inputs persist across refresh/restarts. Keep file bytes in the private MEDIA_ROOT volume.
    with transaction.atomic():
        check_generation(owner)
        job = GenerationJob.objects.create(owner_sub=owner,prompt=prompt,provider=provider,
                                           output_format=output_format,parameters=params)
        for f in uploaded:
            safe_name = os.path.basename(f.name.replace('\\','/'))[:240]
            inp = GenerationJobInput(job=job, filename=safe_name)
            inp.file.save(safe_name, f, save=True)
    return Response({'job': _job_record(job)},status=202)


@api_view(['GET', 'DELETE'])
@permission_classes([IsAuthenticated])
def generation_job_detail(request, pk):
    owner = request.user.sub

    if request.method == 'GET':
        job = get_object_or_404(
            _with_artifact_name(public_jobs(GenerationJob.objects.all())),
            pk=pk,
            owner_sub=owner,
        )

        return Response({
            'job': _job_record(job)
        })

    with transaction.atomic():
        # Lock the same database row used by the worker.
        job = get_object_or_404(
            _with_artifact_name(public_jobs(GenerationJob.objects.select_for_update())),
            pk=pk,
            owner_sub=owner,
        )

        if job.status == 'queued':
            job.cancel_requested = True
            job.status = 'cancelled'
            job.stage = 'Cancelled'
            job.finished_at = timezone.now()

            job.save(update_fields=[
                'cancel_requested',
                'status',
                'stage',
                'finished_at',
            ])

            uploads = list(job.uploads.all())

            paths = [
                upload.file.name
                for upload in uploads
                if upload.file.name
            ]

            storage = GenerationJobInput._meta.get_field(
                'file'
            ).storage

            job.uploads.all().delete()

            # Remove physical files only after DB commit.
            transaction.on_commit(
                lambda: _delete_job_uploads(
                    storage,
                    paths,
                )
            )

        elif job.status == 'running':
            if not job.cancel_requested:
                job.cancel_requested = True

                # Never overwrite the worker's status,
                # progress, stage or completion timestamp.
                job.save(update_fields=[
                    'cancel_requested',
                ])

        # Terminal states remain unchanged.
        result = _job_record(job)

    return Response({
        'job': result
    })



# PHASE8_4_FAILED_JOB_CLEANUP_V1: cleanup is distinct from cancellation.
@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def remove_failed_generation_job(request, pk):
    """Remove only the current user's failed job, never a live or successful job."""
    with transaction.atomic():
        job = get_object_or_404(
            public_jobs(GenerationJob.objects.select_for_update()), pk=pk, owner_sub=request.user.sub
        )
        if job.status != 'failed' or job.artifact_id is not None:
            return Response({'detail': 'Only failed jobs without an artifact can be removed.'}, status=409)
        paths = [upload.file.name for upload in job.uploads.all() if upload.file.name]
        storage = GenerationJobInput._meta.get_field('file').storage
        job.delete()
        # Delete private uploaded-input files only after DB commit succeeds.
        transaction.on_commit(lambda: _delete_job_uploads(storage, paths))
    return Response({'deleted': 1, 'job_id': pk})


def _delete_job_uploads(storage, paths):
    for path in paths:
        try:
            storage.delete(path)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('Unable to clean up failed-job input %s', path)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def remove_all_failed_generation_jobs(request):
    """Remove all failed jobs owned by this account; no dependency on a 30-job listing."""
    with transaction.atomic():
        queryset = public_jobs(GenerationJob.objects.select_for_update()).filter(
            owner_sub=request.user.sub, status='failed', artifact_id__isnull=True
        )
        job_ids = list(queryset.values_list('id', flat=True))
        uploads = GenerationJobInput.objects.filter(job_id__in=job_ids)
        paths = [upload.file.name for upload in uploads if upload.file.name]
        storage = GenerationJobInput._meta.get_field('file').storage
        GenerationJob.objects.filter(id__in=job_ids).delete()
        transaction.on_commit(lambda: _delete_job_uploads(storage, paths))
    return Response({'deleted': len(job_ids)})
