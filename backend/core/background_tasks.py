"""Internal broker tasks carry no prompt, owner, credentials or job ID.

Each delivery asks the existing authoritative DB queue to process one item.
Duplicate or stale deliveries cannot select completed or cancelled jobs.
"""
import os
from django.db import close_old_connections
from config.celery_app import app
from core.worker_activity import observed_tick


def _require_mode():
    if os.getenv('RAG_TASK_EXECUTION_MODE', 'polling') != 'celery':
        raise RuntimeError('Celery execution mode is not enabled.')


@app.task(name='rag.phase13.generation_tick', ignore_result=True, max_retries=0)
def generation_tick():
    _require_mode()
    from core.background_lock import GenerationBusy
    from artifacts.management.commands.generation_worker import process_one
    close_old_connections()
    try:
        return observed_tick('generation', process_one)
    except GenerationBusy:
        return False
    finally:
        close_old_connections()


@app.task(name='rag.phase14.workflow_tick', ignore_result=True, max_retries=0)
def workflow_tick():
    _require_mode()
    from ai_frameworks.langgraph_agent.advanced.admission import AdvancedBusy
    from enterprise_workflows.execution import process_one
    close_old_connections()
    try:
        return observed_tick('workflow', process_one)
    except AdvancedBusy:
        return False
    finally:
        close_old_connections()


@app.task(name='rag.phase15.evaluation_tick', ignore_result=True, max_retries=0)
def evaluation_tick():
    _require_mode()
    from ai_frameworks.langgraph_agent.advanced.admission import AdvancedBusy
    from ai_frameworks.evaluation.quality_execution import process_one
    close_old_connections()
    try:
        return observed_tick('evaluation', process_one)
    except AdvancedBusy:
        return False
    finally:
        close_old_connections()


@app.task(name='rag.phase13.agent_tick', ignore_result=True, max_retries=0)
def agent_tick():
    _require_mode()
    from ai_frameworks.langgraph_agent.advanced.admission import AdvancedBusy
    from chat.durable_execution import process_one
    os.environ.setdefault('RAG_AGENT_EMBED_CACHE', '1')
    close_old_connections()
    try:
        return observed_tick('agent', process_one)
    except AdvancedBusy:
        return False
    finally:
        close_old_connections()


@app.task(name='rag.connectors.sync_tick', ignore_result=True, max_retries=0)
def source_sync_tick():
    _require_mode()
    from connectors.sync import process_one
    close_old_connections()
    try:
        return observed_tick('source_sync', process_one)
    finally:
        close_old_connections()
