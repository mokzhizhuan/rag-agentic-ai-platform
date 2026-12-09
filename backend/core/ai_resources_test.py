import os
import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch
import requests
from core import ai_resources as r


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'RAG_AI_RESOURCES':'1', 'RAG_AI_CONNECT_RETRIES':'1',
                                           'RAG_AI_BREAKER_FAILURES':'2', 'RAG_AI_BREAKER_SECONDS':'1'}, clear=True)
        self.env.start(); self.addCleanup(self.env.stop)
        self.state = patch.object(r, '_state', r.Breaker())
        self.state.start(); self.addCleanup(self.state.stop)
        self.active = 0
        @contextmanager
        def slot(cfg):
            self.active += 1
            try: yield
            finally: self.active -= 1
        self.slot = patch.object(r, 'inference_slot', slot)
        self.slot.start(); self.addCleanup(self.slot.stop)

    def test_disabled(self):
        with patch.dict(os.environ, {'RAG_AI_RESOURCES':'0'}), r.local_call():
            self.assertEqual(self.active, 0)
            p = Mock(return_value='response')
            self.assertEqual(r.local_post(p, 'http://local', timeout=1), 'response')
            p.assert_called_once_with('http://local', timeout=1)

    def test_paid_bypass(self):
        with r.local_call('openai'):
            self.assertEqual(self.active, 0)

    def test_config_bounds(self):
        with patch.dict(os.environ, {'RAG_AI_WAIT_SECONDS':'31'}):
            with self.assertRaises(ValueError): r.settings()

    def test_retry_connect_timeout_only(self):
        p = Mock(side_effect=[requests.ConnectTimeout(), 'response'])
        with patch.object(r.time, 'sleep') as sleep:
            self.assertEqual(r.local_post(p, 'http://local', json={'model':'x'}), 'response')
        self.assertEqual(p.call_count, 2)
        sleep.assert_called_once_with(.2)
        self.assertEqual(p.call_args.kwargs['json']['keep_alive'], '60s')
        self.assertEqual(p.call_args.kwargs['timeout'], (10,180))
        self.assertFalse(p.call_args.kwargs['allow_redirects'])

    def test_no_uncertain_retry(self):
        for exc in (requests.ReadTimeout(), requests.ConnectionError(), requests.HTTPError()):
            p = Mock(side_effect=exc)
            with self.assertRaises(type(exc)): r.local_post(p, 'http://local')
            self.assertEqual(p.call_count, 1)

    def test_breaker_half_open_success(self):
        for _ in range(2):
            with self.assertRaises(requests.ConnectionError), r.local_call():
                raise requests.ConnectionError()
        with self.assertRaises(r.ResourceError), r.local_call(): self.fail('open')
        with patch.object(r.time, 'monotonic', return_value=r._state.until+1):
            with r.local_call(): self.assertTrue(r._state.probing)
        self.assertEqual(r._state, r.Breaker())

    def test_breaker_failed_probe(self):
        r._state.until = 1
        with patch.object(r.time, 'monotonic', return_value=2):
            with self.assertRaises(requests.ReadTimeout), r.local_call(): raise requests.ReadTimeout()
        self.assertEqual(r._state.until, 3)
        self.assertFalse(r._state.probing)

    def test_http_classification(self):
        for status, kind in ((401,'upstream_rejected'), (404,'upstream_rejected'), (429,'upstream_unavailable'), (503,'upstream_unavailable')):
            resp = requests.Response(); resp.status_code = status
            self.assertEqual(r.failure_kind(requests.HTTPError(response=resp)), kind)

    def test_stream_close_releases(self):
        closed = []
        def source():
            try: yield 'first'; yield 'second'
            finally: closed.append(True)
        stream = r.guarded_stream(source)
        self.assertEqual(next(stream), 'first')
        self.assertEqual(self.active, 1)
        stream.close()
        self.assertEqual(self.active, 0)
        self.assertEqual(closed, [True])

    def test_stream_failure_not_replayed(self):
        def source():
            yield 'first'
            raise requests.ReadTimeout()
        factory = Mock(side_effect=source)
        stream = r.guarded_stream(factory)
        self.assertEqual(next(stream), 'first')
        with self.assertRaises(requests.ReadTimeout): next(stream)
        self.assertEqual(factory.call_count, 1)
        self.assertEqual(self.active, 0)
        self.assertEqual(r._state.failures, 1)
