"""Cross-process generation admission; separate from the advanced-agent lock."""
from contextlib import contextmanager
from django.db import connections


class GenerationBusy(Exception):
    pass


@contextmanager
def generation_lock():
    import psycopg
    db = connections['default'].settings_dict
    # Dedicated connection; never hold a database transaction over inference.
    # Namespace 1101003: 1=advanced admission, 2=agent enqueue, 3=generation.
    keys = (1101003, 3)
    with psycopg.connect(dbname=db['NAME'], user=db['USER'], password=db['PASSWORD'],
                         host=db['HOST'] or 'localhost', port=db['PORT'] or 5432,
                         connect_timeout=5, application_name='rag-generation-admission',
                         autocommit=True) as conn:
        if not conn.execute('SELECT pg_try_advisory_lock(%s,%s)', keys).fetchone()[0]:
            raise GenerationBusy('Generation admission busy.')
        try:
            yield
        finally:
            # Closing this dedicated connection also releases the session lock.
            conn.execute('SELECT pg_advisory_unlock(%s,%s)', keys)
