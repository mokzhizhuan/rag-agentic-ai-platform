"""Opt-in local Celery transport; PostgreSQL remains the durable queue."""
import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
app = Celery('rag_phase13', include=['core.background_tasks'])
app.conf.update(
    broker_url='redis://redis-broker:6379/0',
    result_backend=None,
    task_ignore_result=True,
    task_store_errors_even_if_ignored=False,
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    task_default_queue='rag-phase13-tasks',
    task_default_exchange='rag-phase13-tasks',
    task_default_routing_key='rag-phase13-tasks',
    task_acks_late=False,
    task_reject_on_worker_lost=False,
    task_publish_retry=False,
    worker_concurrency=1,
    worker_prefetch_multiplier=1,
    worker_disable_prefetch=True,
    worker_enable_remote_control=False,
    worker_send_task_events=False,
    task_send_sent_event=False,
    task_soft_time_limit=840,
    task_time_limit=900,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        'visibility_timeout': 1800,
        'socket_connect_timeout': 2,
        'socket_timeout': 2,
    },
    broker_pool_limit=2,
    timezone='UTC',
    enable_utc=True,
    # One embedded scheduler in the optional worker. Messages are disposable
    # wake-ups, not job identities. Expired ticks never replay a specific job.
    beat_scheduler='core.bounded_scheduler:BoundedScheduler',
    beat_schedule={
        'generation-tick': {
            'task': 'rag.phase13.generation_tick',
            'schedule': 2.0,
            'options': {'expires': 6},
        },
        'workflow-tick': {
            'task': 'rag.phase14.workflow_tick',
            'schedule': 3.0,
            'options': {'expires': 6},
        },
        'evaluation-tick': {
            'task': 'rag.phase15.evaluation_tick',
            'schedule': 5.0,
            'options': {'expires': 6},
        },
        'source-sync-tick': {
            'task': 'rag.connectors.sync_tick',
            'schedule': 5.0,
            'options': {'expires': 6},
        },
        'agent-tick': {
            'task': 'rag.phase13.agent_tick',
            'schedule': 2.0,
            'options': {'expires': 6},
        },
    },
)
