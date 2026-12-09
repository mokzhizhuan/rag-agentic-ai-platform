import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from core.operational_log import correlation, emit, _context
from core import worker_activity


class OperationalLogTests(TestCase):
    def test_allowlisted_fields_only(self):
        with self.assertLogs('rag.operations', 'INFO') as captured:
            emit('ai.failure', provider='ollama', failure='connection', prompt='private', password='private', outcome='private')
        data = json.loads(captured.records[0].getMessage())
        self.assertEqual(data['failure'],'connection')
        self.assertNotIn('private',captured.records[0].getMessage())

    def test_context_restored(self):
        with correlation():
            outer = _context.get()
            with correlation():
                self.assertNotEqual(_context.get(),outer)
            self.assertEqual(_context.get(),outer)
        self.assertIsNone(_context.get())

    def test_worker_observation(self):
        with TemporaryDirectory() as d, patch.object(worker_activity,'MARKER',Path(d)/'marker'):
            self.assertEqual(worker_activity.observation()['status'],'not_observed')
            with self.assertLogs('rag.operations','INFO'):
                self.assertTrue(worker_activity.observed_tick('agent',lambda: True))
            self.assertEqual(worker_activity.observation()['state'],'idle')
            self.assertEqual(worker_activity.observation(now=10**10)['status'],'stale')

    def test_idle_tick_no_log_and_error_preserved(self):
        with TemporaryDirectory() as d, patch.object(worker_activity,'MARKER',Path(d)/'marker'):
            with patch('core.worker_activity.emit') as event:
                self.assertFalse(worker_activity.observed_tick('agent',lambda: False))
                event.assert_not_called()
            with self.assertLogs('rag.operations','INFO') as captured:
                with self.assertRaisesRegex(ValueError,'private'):
                    worker_activity.observed_tick('agent',lambda: (_ for _ in ()).throw(ValueError('private')))
            self.assertNotIn('private',captured.records[0].getMessage())
            self.assertIsNone(_context.get())
