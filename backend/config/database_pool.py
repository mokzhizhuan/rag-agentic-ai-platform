"""Bounded ORM pool. Session-lock connections are deliberately separate."""
import os


def reset_session(conn):
    # Pool invokes this with an idle connection. Do not reset Django's timezone.
    original = conn.autocommit
    try:
        conn.autocommit = True
        conn.execute('SELECT pg_advisory_unlock_all()')
    finally:
        conn.autocommit = original


def configure_database(db):
    flag = os.getenv('RAG_DB_POOL', '0')
    if flag not in ('0', '1'):
        raise ValueError('Invalid RAG_DB_POOL flag.')
    if flag == '0':
        return
    maximum = int(os.getenv('RAG_DB_POOL_MAX', '4'))
    if not 1 <= maximum <= 8:
        raise ValueError('RAG_DB_POOL_MAX must be between 1 and 8.')
    db['CONN_MAX_AGE'] = 0
    db['CONN_HEALTH_CHECKS'] = True
    db.setdefault('OPTIONS', {})['pool'] = {
        'min_size': 1, 'max_size': maximum, 'timeout': 5,
        'max_waiting': 16, 'max_idle': 60, 'max_lifetime': 900,
        'reconnect_timeout': 15, 'num_workers': 1, 'reset': reset_session,
    }
