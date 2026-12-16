"""Mocked scheduler tests; no broker, database or providers contacted."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import redis
from celery.beat import PersistentScheduler
from core.bounded_scheduler import BoundedScheduler, READY_LIMIT


class BoundedSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = object.__new__(BoundedScheduler)
        self.scheduler.app = SimpleNamespace(conf=SimpleNamespace(
            task_default_queue='rag-phase13-tasks', broker_transport_options={}))
        self.scheduler.reserve = MagicMock()
        self.entry = SimpleNamespace(name='generation-tick')

    def test_below_limit_publishes(self):
        with patch.object(self.scheduler, 'ready_depth', return_value=READY_LIMIT-1), \
                patch.object(PersistentScheduler, 'apply_async', return_value='sent') as send:
            self.assertEqual(self.scheduler.apply_async(self.entry), 'sent')
            send.assert_called_once_with(self.entry, producer=None, advance=True)

    def test_full_skips_and_advances(self):
        with patch.object(self.scheduler, 'ready_depth', return_value=READY_LIMIT), \
                patch.object(PersistentScheduler, 'apply_async') as send:
            self.assertIsNone(self.scheduler.apply_async(self.entry))
            send.assert_not_called()
            self.scheduler.reserve.assert_called_once_with(self.entry)

    def test_beat_already_reserved(self):
        with patch.object(self.scheduler, 'ready_depth', return_value=99):
            self.scheduler.apply_async(self.entry, advance=False)
        self.scheduler.reserve.assert_not_called()

    def test_broker_failure_skips(self):
        with patch.object(self.scheduler, 'ready_depth', side_effect=redis.exceptions.ConnectionError('sensitive')), \
                patch.object(PersistentScheduler, 'apply_async') as send, \
                self.assertLogs('core.bounded_scheduler', 'WARNING') as logs:
            self.assertIsNone(self.scheduler.apply_async(self.entry))
            send.assert_not_called()
            self.assertNotIn('sensitive', str(logs.output))

    def test_resumes_when_drained(self):
        with patch.object(self.scheduler, 'ready_depth', side_effect=[8, 0]), \
                patch.object(PersistentScheduler, 'apply_async', return_value='sent') as send:
            self.assertIsNone(self.scheduler.apply_async(self.entry, advance=False))
            self.assertEqual(self.scheduler.apply_async(self.entry, advance=False), 'sent')
            send.assert_called_once()

    def test_priority_buckets_counted(self):
        client = MagicMock()
        self.scheduler.__dict__['depth_client'] = client
        pipe = client.pipeline.return_value.__enter__.return_value
        pipe.execute.return_value = [1, 2, 3, 4]
        self.assertEqual(self.scheduler.ready_depth(), 10)
        self.assertEqual([c.args[0] for c in pipe.llen.call_args_list],
                         ['rag-phase13-tasks'] + [f'rag-phase13-tasks\x06\x16{i}' for i in (3,6,9)])

    def test_repeated_ticks_do_not_grow_full_queue(self):
        with patch.object(self.scheduler, 'ready_depth', return_value=8), \
                patch.object(PersistentScheduler, 'apply_async') as send:
            for _ in range(100):
                self.scheduler.apply_async(self.entry, advance=False)
            send.assert_not_called()
