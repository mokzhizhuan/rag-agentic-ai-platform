"""One case/framework per disposable tick. No replay of uncertain work."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from ai_frameworks.langgraph_agent.advanced.admission import locked_advanced_run
from core import access
from .models import QualityJob
from .quality_contract import cases, digest, summarize
from . import quality_capture as adapter

ACTIVE = ('queued','running')
TTL = timedelta(hours=6)


def finish(job,status,code=''):
    if status == 'completed' and access.problem(job.owner_sub,'evaluation.write'):
        status,code = 'failed','access_revoked'
    job.status = status
    job.error_code = code
    job.finished_at = timezone.now()
    if status != 'completed':
        job.gate = {'status':'review','reason':code or status}
    job.save()


def cancel(job):
    if job.status in ACTIVE:
        job.cancel_requested = True
        if job.status == 'running':
            job.save(update_fields=['cancel_requested','updated_at'])
        else: finish(job,'cancelled')


@transaction.atomic
def claim():
    # A session-level advanced-run lock is held by process_one across work.
    for job in QualityJob.objects.select_for_update().filter(status='running'):
        finish(job,'cancelled' if job.cancel_requested else 'interrupted','uncertain_execution')
    for job in QualityJob.objects.select_for_update().filter(status='queued',created_at__lte=timezone.now()-TTL):
        finish(job,'failed','deadline_expired')
    job = QualityJob.objects.select_for_update().filter(status='queued').order_by('created_at','pk').first()
    if job is None: return None
    if job.cancel_requested:
        finish(job,'cancelled'); return None
    if access.problem(job.owner_sub,'evaluation.write'):
        finish(job,'failed','access_revoked'); return None
    job.status='running'; job.save(update_fields=['status','updated_at']); return job.pk


def identities(dataset, configuration):
    return [(case['case_id'],engine) for case in dataset.cases for engine in configuration['engines']]


def compatible(base, job):
    return bool(base and base.owner_sub == job.owner_sub and base.dataset_id == job.dataset_id
        and base.status == 'completed' and base.gate.get('status') == 'pass'
        and base.configuration == job.configuration)


def step(job_id):
    job = QualityJob.objects.select_related('dataset','baseline').get(pk=job_id,status='running')
    if job.cancel_requested:
        with transaction.atomic():
            current = QualityJob.objects.select_for_update().get(pk=job_id)
            if current.status == 'running' and current.cancel_requested: finish(current,'cancelled')
        return
    if (job.owner_sub != job.dataset.owner_sub or cases(job.dataset.cases) != job.dataset.cases
            or digest(job.dataset.cases) != job.dataset.digest or job.cursor != len(job.results)
            or (job.baseline_id is not None and not compatible(job.baseline,job))):
        raise ValueError('Invalid evaluation identity.')
    expected = identities(job.dataset,job.configuration)
    if (not 0 <= job.cursor < len(expected) or [(r['case_id'],r['engine']) for r in job.results] != expected[:job.cursor]):
        raise ValueError('Invalid evaluation cursor.')
    adapter.check_configuration(job.owner_sub,job.dataset,job.configuration)
    cid,engine = expected[job.cursor]
    case = next(c for c in job.dataset.cases if c['case_id'] == cid)
    # Exceptions from capture terminate this job. No automatic retry of an
    # inference that may already have been sent to the model.
    row = adapter.capture(job.owner_sub,case,engine,job.configuration)
    if (row['case_id'],row['engine']) != (cid,engine):
        raise ValueError('Invalid capture identity.')
    adapter.check_configuration(job.owner_sub,job.dataset,job.configuration)
    with transaction.atomic():
        current = QualityJob.objects.select_for_update().get(pk=job_id)
        if current.status != 'running' or any(getattr(current,k) != getattr(job,k) for k in (
                'owner_sub','dataset_id','baseline_id','configuration','cursor','results')):
            raise ValueError('Evaluation job changed.')
        if current.cancel_requested:
            finish(current,'cancelled'); return
        if current.created_at + TTL <= timezone.now():
            finish(current,'failed','deadline_expired'); return
        current.results = [*current.results,row]; current.cursor += 1
        if current.cursor == len(expected):
            base = job.baseline if job.baseline_id else None
            current.gate = summarize(current.results,expected,job.configuration['semantic'],
                baseline=base.results if base else None, baseline_compatible=compatible(base,job) if base else True)
            finish(current,'completed')
        else:
            current.status='queued'; current.save()


def process_one():
    with locked_advanced_run():
        job_id=claim()
        if job_id is None: return False
        try: step(job_id)
        except Exception:
            with transaction.atomic():
                job = QualityJob.objects.select_for_update().get(pk=job_id)
                if job.status == 'running':
                    finish(job,'cancelled' if job.cancel_requested else 'interrupted','item_failed')
        return True
