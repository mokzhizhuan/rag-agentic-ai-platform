"""Read-only query plans and supervised local connection lifecycle checks."""
import json
import os
from statistics import median
from time import perf_counter
from uuid import uuid4

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def main():
    import django
    django.setup()
    from django.db import connection, transaction
    from knowledge.models import KnowledgeDocument, KnowledgeChunk
    from artifacts.jobs import GenerationJob
    from chat.models import AgentRun, Conversation
    from pgvector.django import CosineDistance
    from psycopg_pool import PoolTimeout
    import psycopg

    if connection.settings_dict['NAME'] != 'ragdb':
        raise RuntimeError('Expected local ragdb.')
    pooled = bool(connection.settings_dict.get('OPTIONS', {}).get('pool'))
    report = {'status': 'fail', 'pool_enabled': pooled, 'samples': 20,
              'checks': {}, 'plans': {}, 'scope': 'local ORM connection checkout and SELECT; read-only query plans; no inference'}
    checks = report['checks']

    def sql(statement, args=None):
        with connection.cursor() as cursor:
            cursor.execute(statement, args)
            return cursor.fetchone()[0]

    def plan_summary(node):
        result = {k: node[k] for k in ('Node Type', 'Index Name', 'Actual Rows', 'Actual Total Time', 'Shared Hit Blocks', 'Shared Read Blocks') if k in node}
        result['children'] = [plan_summary(child) for child in node.get('Plans', [])]
        return result

    try:
        sql('SELECT 1')
        connection.close()
        times, pids = [], []
        for _ in range(20):
            start = perf_counter()
            pid = sql('SELECT pg_backend_pid()')
            connection.close()
            times.append((perf_counter() - start) * 1000)
            pids.append(pid)
        report['checkout_median_ms'] = median(times)
        report['checkout_p95_ms'] = sorted(times)[18]
        report['distinct_backend_pids'] = len(set(pids))
        checks['checkout_completed'] = len(pids) == 20
        if pooled:
            checks['connection_reuse'] = len(set(pids)) < len(pids)
        else:
            checks['direct_connections'] = len(set(pids)) == len(pids)
        owner = KnowledgeDocument.objects.order_by('pk').values_list('owner_sub', flat=True).first() or 'phase13-db-empty-' + uuid4().hex
        queries = {
            'ready_documents': KnowledgeDocument.objects.filter(owner_sub=owner, status='ready').order_by('-created_at')[:50],
            'generation_queue': GenerationJob.objects.filter(status='queued', cancel_requested=False).order_by('id')[:1],
            'generation_owner_active': GenerationJob.objects.filter(owner_sub=owner, status__in=['queued', 'running']).order_by(),
            'agent_queue': AgentRun.objects.filter(status='queued').order_by('created_at')[:1],
            'agent_owner_active': AgentRun.objects.filter(owner_sub=owner, status__in=['queued','running','awaiting_approval']).order_by(),
            'conversations': Conversation.objects.filter(owner_sub=owner).order_by('-updated_at')[:100],
        }
        sample = KnowledgeChunk.objects.filter(document__owner_sub=owner, document__status='ready', embedding__isnull=False).select_related('document').first()
        if sample is not None:
            base = KnowledgeChunk.objects.filter(document__owner_sub=owner, document__status='ready', document__embedding_provider=sample.document.embedding_provider, document__embedding_model=sample.document.embedding_model)
            exact = base.annotate(distance=CosineDistance('embedding', sample.embedding)).order_by('distance', 'pk')[:5]
            optimized = base.select_related('document').annotate(distance=CosineDistance('embedding', sample.embedding)).order_by('distance', 'pk')[:5]
            before = [(c.pk, float(c.distance)) for c in exact]
            after = [(c.pk, float(c.distance)) for c in optimized]
            checks['exact_retrieval_equivalent'] = before == after and all(c.document.owner_sub == owner for c in optimized)
            queries['exact_vector'] = optimized
            report['vector_scope'] = 'one existing owner/provider/model; exact search only'
        else:
            report['vector_scope'] = 'skipped: no ready embedded chunk for sampled owner'
        for name, qs in queries.items():
            data = json.loads(qs.explain(format='JSON', analyze=True, buffers=True))[0]
            report['plans'][name] = {'planning_ms': data.get('Planning Time'), 'execution_ms': data.get('Execution Time'), 'plan': plan_summary(data['Plan'])}
        report['row_counts'] = {'documents': KnowledgeDocument.objects.count(), 'chunks': KnowledgeChunk.objects.count(), 'generation_jobs': GenerationJob.objects.count(), 'agent_runs': AgentRun.objects.count(), 'conversations': Conversation.objects.count()}
        checks['query_plans'] = len(report['plans']) == len(queries)
        # A unique test lock namespace/key, no application locks are affected.
        key = (1350900, int.from_bytes(uuid4().bytes[:4], 'big', signed=True))
        db = connection.settings_dict
        with psycopg.connect(dbname=db['NAME'], user=db['USER'], password=db['PASSWORD'], host=db['HOST'], port=db['PORT'], autocommit=True, connect_timeout=5) as separate:
            with transaction.atomic():
                sql('SELECT pg_advisory_xact_lock(%s,%s)', key)
                checks['transaction_lock_excludes_peer'] = not separate.execute('SELECT pg_try_advisory_lock(%s,%s)', key).fetchone()[0]
            checks['transaction_lock_released'] = separate.execute('SELECT pg_try_advisory_lock(%s,%s)', key).fetchone()[0]
            connection.close()
            checks['dedicated_lock_preserved'] = not sql('SELECT pg_try_advisory_lock(%s,%s)', key)
            separate.execute('SELECT pg_advisory_unlock(%s,%s)', key)
            if pooled:
                checks['session_lock_acquired'] = sql('SELECT pg_try_advisory_lock(%s,%s)', key)
                connection.close()
                # Reset is asynchronous; wait only on the isolated test lock.
                import time
                acquired = False
                for _ in range(50):
                    if separate.execute('SELECT pg_try_advisory_lock(%s,%s)', key).fetchone()[0]:
                        acquired = True
                        separate.execute('SELECT pg_advisory_unlock(%s,%s)', key)
                        break
                    time.sleep(.1)
                checks['pool_reset_releases_lock'] = acquired
        connection.close()
        if pooled:
            pool = connection.pool
            borrowed = []
            try:
                for _ in range(pool.max_size):
                    borrowed.append(pool.getconn(timeout=5))
                try:
                    extra = pool.getconn(timeout=.2)
                except PoolTimeout:
                    checks['pool_capacity_enforced'] = True
                else:
                    pool.putconn(extra)
                    checks['pool_capacity_enforced'] = False
                # Simulate loss of one idle physical session, not an outage.
                broken = borrowed.pop()
                broken.close()
                pool.putconn(broken)
            finally:
                for conn in borrowed:
                    pool.putconn(conn)
            checks['checkout_after_closed_connection'] = sql('SELECT 1') == 1
            connection.close()
            report['pool_stats'] = pool.get_stats()
        report['status'] = 'pass' if all(checks.values()) else 'fail'
    except Exception as exc:
        report['error_type'] = type(exc).__name__
    finally:
        connection.close()
        if pooled:
            connection.close_pool()
        print(json.dumps(report, sort_keys=True))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
