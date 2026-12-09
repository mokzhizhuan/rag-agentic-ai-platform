import os
from unittest import TestCase
from unittest.mock import Mock, patch
from config.database_pool import configure_database, reset_session


class DatabaseConfigurationTests(TestCase):
    def test_disabled_preserves_settings(self):
        db = {'OPTIONS': {'example': 1}}
        with patch.dict(os.environ, {'RAG_DB_POOL': '0'}):
            configure_database(db)
        self.assertEqual(db, {'OPTIONS': {'example': 1}})

    def test_bounded_pool(self):
        db = {}
        with patch.dict(os.environ, {'RAG_DB_POOL': '1', 'RAG_DB_POOL_MAX': '4'}):
            configure_database(db)
        self.assertEqual(db['CONN_MAX_AGE'], 0)
        self.assertTrue(db['CONN_HEALTH_CHECKS'])
        self.assertEqual(db['OPTIONS']['pool']['max_size'], 4)
        self.assertEqual(db['OPTIONS']['pool']['timeout'], 5)

    def test_invalid_configuration(self):
        for flag, maximum in [('bad', '4'), ('1', '0'), ('1', '9'), ('1', 'bad')]:
            with patch.dict(os.environ, {'RAG_DB_POOL': flag, 'RAG_DB_POOL_MAX': maximum}):
                with self.assertRaises(ValueError):
                    configure_database({})

    def test_reset_restores_autocommit(self):
        conn = Mock(autocommit=False)
        reset_session(conn)
        conn.execute.assert_called_once_with('SELECT pg_advisory_unlock_all()')
        self.assertFalse(conn.autocommit)

    def test_reset_failure_propagates(self):
        conn = Mock(autocommit=False)
        conn.execute.side_effect = RuntimeError('reset failed')
        with self.assertRaises(RuntimeError):
            reset_session(conn)
        self.assertFalse(conn.autocommit)
