"""One advanced run across Django processes using a PostgreSQL session lock."""
from contextlib import contextmanager

class AdvancedBusy(Exception):
    pass

@contextmanager
def locked_advanced_run():
    import psycopg
    from ..persistence.checkpointer import get_checkpoint_conninfo
    # Two-int advisory-lock namespace is distinct from the legacy bigint thread locks.
    keys=(1101003, 1)
    with psycopg.connect(get_checkpoint_conninfo(), autocommit=True) as conn:
        if not conn.execute('SELECT pg_try_advisory_lock(%s, %s)',keys).fetchone()[0]:
            raise AdvancedBusy('An advanced agent is already running. Try again after it finishes.')
        try:
            yield
        finally:
            conn.execute('SELECT pg_advisory_unlock(%s, %s)',keys)
