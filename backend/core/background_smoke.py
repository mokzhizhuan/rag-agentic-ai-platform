"""Opt-in local Ollama benchmark. Real worker must be running; no eager tasks.

The internal authenticated API requests are synthetic, not Keycloak logins.
No private document retrieval or paid inference is requested. No cleanup.
"""
import json
import os
import time
from uuid import uuid4

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def main():
    import django
    django.setup()
    from django.db import connection, close_old_connections
    from rest_framework.test import APIRequestFactory, force_authenticate
    from core.authentication import TokenUser
    from artifacts.jobs import GenerationJob
    from artifacts.models import GeneratedArtifact
    from artifacts.job_views import generation_jobs
    from chat.durable_models import AgentRun, AgentApproval
    from chat.durable_views import runs
    from knowledge.models import KnowledgeDocument

    if connection.settings_dict['NAME'] != 'ragdb':
        raise RuntimeError('Expected local ragdb.')
    if (GenerationJob.objects.filter(status__in=['queued', 'running']).exists()
            or AgentRun.objects.filter(status__in=['queued', 'running', 'awaiting_approval']).exists()
            or AgentApproval.objects.filter(status__in=['pending', 'approved']).exists()
            or KnowledgeDocument.objects.filter(status='processing').exists()):
        raise RuntimeError('Workloads must be idle before the benchmark.')
    run_id = uuid4().hex
    owner = 'phase13-celery-' + run_id
    prompt = 'Phase13 worker smoke ' + run_id + ' - Write one sentence about a blue sky.'
    factory = APIRequestFactory()
    report = {'benchmark': 'phase13-celery-live', 'status': 'fail',
              'scope': 'synthetic internal API requests and supervised Celery execution mode',
              'keycloak_login_tested': False, 'automatic_cleanup': False}

    def submit(view, path, payload):
        req = factory.post(path, payload, format='json')
        force_authenticate(req, user=TokenUser({'sub': owner}))
        response = view(req)
        if response.status_code != 202:
            raise RuntimeError('Synthetic submission rejected.')
        return response.data

    def wait(model, pk, terminal):
        deadline = time.monotonic() + 960
        while True:
            close_old_connections()
            record = model.objects.get(pk=pk, owner_sub=owner)
            if record.status in terminal or time.monotonic() >= deadline:
                return record
            time.sleep(2)

    def delta(start, end):
        return (end-start).total_seconds()*1000 if start and end and start <= end else None

    try:
        gen_id = submit(generation_jobs, '/api/artifacts/jobs/', {
            'prompt': prompt, 'provider': 'ollama', 'format': 'word',
        })['job']['id']
        report['generation_job_id'] = gen_id
        job = wait(GenerationJob, gen_id, {'completed', 'failed', 'cancelled'})
        artifact = GeneratedArtifact.objects.filter(pk=job.artifact_id, owner_sub=owner).first()
        checks = {
            'completed': job.status == 'completed', 'owner_matches': job.owner_sub == owner,
            'exact_prompt': job.prompt == prompt, 'ollama': job.provider == 'ollama',
            'word': job.output_format == 'word',
            'artifact_exists': bool(artifact and artifact.byte_size > 0 and artifact.content.name
                                    and artifact.content.storage.exists(artifact.content.name)),
            'artifact_owner': bool(artifact and artifact.owner_sub == owner),
            'timestamps': bool(job.started_at and job.finished_at and job.created_at <= job.started_at <= job.finished_at),
        }
        report['generation'] = {'status': job.status, 'checks': checks,
                                'queue_ms': delta(job.created_at, job.started_at),
                                'execution_ms': delta(job.started_at, job.finished_at),
                                'total_ms': delta(job.created_at, job.finished_at)}
        if not all(checks.values()):
            raise RuntimeError('Generation acceptance failed.')
        objective = 'Calculate 2+2 and report the result.'
        agent_id = submit(runs, '/api/chat/agent-runs/', {
            'objective': objective, 'request_id': str(uuid4()),
            'mode': 'single', 'approval_policy': 'automatic',
        })['id']
        report['agent_run_id'] = agent_id
        run = wait(AgentRun, agent_id, {'completed', 'failed', 'cancelled', 'interrupted', 'awaiting_approval'})
        started = list(run.events.filter(payload__status='running').values_list('created_at', flat=True))
        checks = {
            'completed': run.status == 'completed', 'owner_matches': run.owner_sub == owner,
            'exact_objective': run.objective == objective, 'one_running_event': len(started) == 1,
            'answer_present': bool(run.answer.strip()), 'no_private_sources': run.sources == [],
            'checkpoint_cleared': run.checkpoint == {} and not run.in_flight,
            'timestamps': bool(len(started) == 1 and run.finished_at and run.created_at <= started[0] <= run.finished_at),
        }
        report['agent'] = {'status': run.status, 'error_code': run.error_code, 'checks': checks,
                           'queue_ms': delta(run.created_at, started[0]) if started else None,
                           'execution_ms': delta(started[0], run.finished_at) if started else None,
                           'total_ms': delta(run.created_at, run.finished_at)}
        if not all(checks.values()):
            raise RuntimeError('Agent acceptance failed; distinguish model and transport failure.')
        report['status'] = 'pass'
    except Exception as exc:
        report['error_type'] = type(exc).__name__
    finally:
        close_old_connections()
        print(json.dumps(report, sort_keys=True))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
