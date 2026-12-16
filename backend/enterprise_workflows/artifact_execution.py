"""Durable, non-blocking, owner-bound grounded exports on the existing job queue.
All payload bytes are bounded DB data; legacy GeneratedArtifact APIs cannot access them.
Lock order for this path: WorkflowRun, workflow/evidence, WorkflowArtifact, GenerationJob.
"""
from hashlib import sha256
from hmac import compare_digest
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from artifacts.jobs import GenerationJob
from .models import WorkflowRun, WorkflowArtifact
from . import artifact_workflow as contract, artifact_render, adapters, bindings, provenance, publication, governed_tools
from .validation import digest
from knowledge.grounding import ABSTENTION

MARKER = 'workflow_export_v1'
INTERNAL_PROVIDER = 'workflow_export'
JOB_PROMPT = 'Render an approved grounded workflow export.'
RUN_TTL = timedelta(minutes=30)


def is_workflow_job(job):
    return (job.provider == INTERNAL_PROVIDER or isinstance(job.parameters, dict) and MARKER in job.parameters)


def public_jobs(queryset):
    # Subquery avoids SELECT FOR UPDATE on the nullable side of an outer join.
    return queryset.exclude(provider=INTERNAL_PROVIDER).exclude(parameters__has_key=MARKER).exclude(pk__in=WorkflowArtifact.objects.values('job_id'))


def valid_deadline(run):
    raw = run.approval_binding.get('expires_at')
    expiry = parse_datetime(raw) if type(raw) is str else None
    if expiry is None or timezone.is_naive(expiry) or min(expiry, run.created_at + RUN_TTL) <= timezone.now():
        raise ValueError('Export approval or run deadline expired.')


def source(run, *, runtime):
    """Under run lock, reconstruct and verify authorized source, not a caller prompt."""
    contract.validate_state(run)
    if run.cursor < len(run.definition['steps'])-1:
        raise ValueError('Export source not ready.')
    publication.lock_workflow_identity(run)
    publication.lock_evidence(run.owner_sub, run.evidence, run.inputs['document_ids'])
    evidence = adapters.registry(run.owner_sub, run.evidence, run.inputs['document_ids'], run.inputs['question'])
    if runtime:
        valid_deadline(run)
        bindings.verify_bound_run(run, evidence)
    else:
        bindings.verify_binding(run, evidence, run.execution_binding['evidence'])
        bindings.verify_approval_binding(run, evidence, run.approval_binding)
    governed_tools.lock_results(run)
    governed_tools.verify_results(run)
    provenance.validate(run, run.provenance, run.answer)
    evaluation = adapters.evaluate(run.answer, evidence)
    if evaluation['status'] not in ('literal_match','abstained'):
        raise ValueError('Export grounding invalid.')
    if run.evaluation and run.evaluation != evaluation:
        raise ValueError('Export evaluation changed.')
    # Tool outputs remain separate from answer and citations.
    data = {
        'policy': contract.POLICY, 'workflow_run_id': str(run.pk),
        'question': run.inputs['question'], 'answer': run.answer,
        'sources': [{k:r[k] for k in ('citation_id','document_id','chunk_index','filename','page')} for r in evidence],
        'provenance': run.provenance, 'evaluation': evaluation,
        'tool_results': [{k:r[k] for k in ('step_id','tool','transport','output','policy')} for r in run.tool_results],
    }
    artifact_render.canonical_bytes(data)
    fingerprint = digest([str(run.pk), run.owner_sub, run.version_id, run.definition, run.inputs, run.evidence,
                          run.execution_binding, run.approval_binding, run.tool_results, data])
    return data, fingerprint


def job_parameters(run, fingerprint):
    return {MARKER: {'run_id': str(run.pk), 'source_digest': fingerprint}}


def verify_job(run, record, job, fingerprint):
    fmt = contract.compile_definition_five(run.definition)['steps'][-1]['format']
    if (record.run_id != run.pk or record.job_id != job.pk or record.format != fmt
            or record.source_digest != fingerprint or job.owner_sub != run.owner_sub
            or job.prompt != JOB_PROMPT or job.provider != INTERNAL_PROVIDER or job.output_format != fmt
            or job.parameters != job_parameters(run, fingerprint) or job.artifact_id is not None
            or job.uploads.exists()):
        raise ValueError('Export job identity changed.')


def verified_payload(record, job):
    if job.status != 'completed' or job.cancel_requested or record.payload is None:
        raise ValueError('Export not complete.')
    payload = bytes(record.payload)
    if len(payload) > contract.MAX_BYTES:
        raise ValueError('Invalid export size.')
    if (type(record.sha256) is not str or not compare_digest(sha256(payload).hexdigest(), record.sha256)
            or record.byte_size != len(payload)):
        raise ValueError('Export integrity changed.')
    artifact_render.validate_payload(record.format, payload)
    return payload


def lock_record(run):
    return WorkflowArtifact.objects.select_for_update().filter(run_id=run.pk).first()


def submit_or_collect(run):
    """Called in a workflow tick under the run row lock; never waits for a job."""
    from core.quotas import check_generation
    data, fingerprint = source(run, runtime=True)
    record = lock_record(run)
    if run.answer == ABSTENTION:
        if record is not None: raise ValueError('Unexpected abstention export.')
        return 'skipped'
    if record is None:
        check_generation(run.owner_sub)
        fmt = contract.compile_definition_five(run.definition)['steps'][-1]['format']
        job = GenerationJob.objects.create(owner_sub=run.owner_sub, prompt=JOB_PROMPT,
            provider=INTERNAL_PROVIDER, output_format=fmt, parameters=job_parameters(run,fingerprint))
        WorkflowArtifact.objects.create(run=run, job=job, format=fmt, source_digest=fingerprint)
        return 'submitted'
    job = GenerationJob.objects.select_for_update().get(pk=record.job_id)
    verify_job(run, record, job, fingerprint)
    if job.status in ('queued','running') and not job.cancel_requested:
        return 'waiting'
    if job.status in ('failed','cancelled') or job.cancel_requested:
        return 'failed'
    verified_payload(record, job)
    return 'completed'


def process_job(job_id):
    """Generation worker entry for internal exports only. No provider fallback."""
    try:
        # Read only the relation identity before acquiring locks in the common order.
        run_id = WorkflowArtifact.objects.values_list('run_id',flat=True).get(job_id=job_id)
        with transaction.atomic():
            run = WorkflowRun.objects.select_for_update().get(pk=run_id)
            if (run.status != 'queued' or run.cancel_requested or run.definition.get('schema') != 5
                    or run.cursor != len(run.definition['steps'])-1):
                raise ValueError('Export workflow unavailable.')
            data, fingerprint = source(run, runtime=True)
            if run.answer == ABSTENTION:
                raise ValueError('Abstention must not create an export.')
            record = lock_record(run)
            if record is None or record.job_id != job_id:
                raise ValueError('Missing export relation.')
            job = GenerationJob.objects.select_for_update().get(pk=job_id)
            if job.status != 'running': return
            verify_job(run, record, job, fingerprint)
            if job.cancel_requested or record.payload is not None or record.sha256 or record.byte_size:
                raise ValueError('Export cannot be replayed.')
            payload = artifact_render.render(record.format, data)
            valid_deadline(run)
            record.payload = payload; record.sha256 = sha256(payload).hexdigest(); record.byte_size = len(payload)
            record.save(update_fields=['payload','sha256','byte_size'])
            job.status = 'completed'; job.stage = 'Approved workflow export rendered'; job.percent = 100
            job.finished_at = timezone.now(); job.error = ''
            job.save(update_fields=['status','stage','percent','finished_at','error'])
    except Exception:
        # No private source or exception details in public status/logs. Rollback removes partial DB payload.
        GenerationJob.objects.filter(pk=job_id,status='running').update(
            status='failed',stage='Workflow export failed',error='Workflow export unavailable.',finished_at=timezone.now())


def cleanup_identity(run, record, job):
    """Validate relation and internal job identity without stale evidence access."""
    return (record.run_id == run.pk and record.job_id == job.pk
            and job.owner_sub == run.owner_sub and job.provider == INTERNAL_PROVIDER
            and job.prompt == JOB_PROMPT and job.output_format == record.format
            and job.parameters == job_parameters(run, record.source_digest)
            and job.artifact_id is None and not job.uploads.exists())


def cancel_or_withhold(run):
    """Called on terminal failure or cancellation under the run lock."""
    record = lock_record(run)
    if record is None: return
    job = GenerationJob.objects.select_for_update().get(pk=record.job_id)
    # Never cancel an unrelated owner's job even if a relation was corrupted.
    if cleanup_identity(run, record, job):
        if job.status in ('queued','running'):
            job.cancel_requested = True
            job.status = 'cancelled'; job.stage = 'Workflow export cancelled'; job.finished_at = timezone.now()
            job.save(update_fields=['cancel_requested','status','stage','finished_at'])
    record.payload = None; record.sha256 = ''; record.byte_size = 0
    record.save(update_fields=['payload','sha256','byte_size'])


def completed_artifact(run):
    """Recheck authorization and integrity at publication/download; no current model call."""
    if run.status != 'completed' or run.definition.get('schema') != 5:
        raise ValueError('Export not published.')
    _, fingerprint = source(run, runtime=False)
    record = lock_record(run)
    if run.answer == ABSTENTION:
        if record is not None: raise ValueError('Unexpected abstention export.')
        return None, None
    if record is None: raise ValueError('Missing export.')
    job = GenerationJob.objects.select_for_update().get(pk=record.job_id)
    verify_job(run, record, job, fingerprint)
    return record, verified_payload(record, job)


def metadata(run, record):
    ext, _ = contract.FORMATS[record.format]
    return {'format': record.format, 'filename': 'workflow-'+str(run.pk)+'.'+ext,
            'byte_size': record.byte_size, 'sha256': record.sha256, 'policy': contract.POLICY,
            'download_path': '/api/workflows/runs/'+str(run.pk)+'/artifact/'}


def delete_run(run):
    """Delete only an authenticated terminal run and its own internal job, atomically."""
    record = lock_record(run)
    job = None
    if record is not None:
        job = GenerationJob.objects.select_for_update().get(pk=record.job_id)
        if not cleanup_identity(run, record, job) or job.status in ('queued','running'):
            raise ValueError('Export cleanup unavailable.')
    run.delete()
    if job is not None: job.delete()
