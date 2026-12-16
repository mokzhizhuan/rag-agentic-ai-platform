import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.http import HttpResponse, StreamingHttpResponse
from django.test import SimpleTestCase, RequestFactory
from core.operational_health import live, ready
from core.operational_log import RequestTelemetry, emit, _context
from core import worker_activity


class OperationalTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_live_no_dependency(self):
        with patch('core.operational_health.dependencies', side_effect=AssertionError):
            response = live(self.factory.get('/api/health/live/'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')

    def test_required_database_failure(self):
        with patch('core.operational_health.dependencies', return_value={'database':False}):
            response = ready(self.factory.get('/api/health/ready/'))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {'status':'unavailable'})

    def test_optional_cache_failure(self):
        with patch('core.operational_health.dependencies', return_value={'database':True,'cache':False}):
            response = ready(self.factory.get('/api/health/ready/'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {'status':'degraded'})

    def test_ready(self):
        with patch('core.operational_health.dependencies', return_value={'database':True,'cache':True}):
            self.assertEqual(json.loads(ready(self.factory.get('/')).content), {'status':'ok'})

    def test_id_generated_and_no_raw_request(self):
        request = self.factory.get('/private/secret?token=secret', HTTP_X_REQUEST_ID='secret', HTTP_AUTHORIZATION='secret')
        with self.assertLogs('rag.operations', level='INFO') as logs:
            response = RequestTelemetry(lambda r: HttpResponse('secret'))(request)
        self.assertRegex(response['X-Request-ID'], r'^[a-f0-9]{32}$')
        self.assertNotIn('secret', ''.join(logs.output))
        self.assertIsNone(_context.get())

    def test_allowlist(self):
        with self.assertLogs('rag.operations', level='INFO') as logs:
            emit('ai.failure', provider='ollama', failure='connection', password='secret', prompt='secret', outcome='secret')
        self.assertNotIn('secret', ''.join(logs.output))
        self.assertIn('connection', ''.join(logs.output))

    def test_stream_preserves_bytes_and_context(self):
        def chunks():
            self.assertIsNotNone(_context.get())
            yield b'a'
            yield b'b'
        with self.assertLogs('rag.operations', level='INFO') as logs:
            response = RequestTelemetry(lambda r: StreamingHttpResponse(chunks()))(self.factory.get('/'))
            iterator = iter(response.streaming_content)
            self.assertEqual(next(iterator), b'a')
            self.assertIsNone(_context.get())
            self.assertEqual(list(iterator), [b'b'])
            response.close()
        self.assertIn('http.stream.closed', ''.join(logs.output))
        self.assertIn(response['X-Request-ID'], ''.join(logs.output))

    def test_stream_early_close(self):
        with self.assertLogs('rag.operations', level='INFO') as logs:
            response = RequestTelemetry(lambda r: StreamingHttpResponse(iter([b'a',b'b'])))(self.factory.get('/'))
            next(iter(response.streaming_content))
            response.close()
        self.assertIn('closed', ''.join(logs.output))
        self.assertIsNone(_context.get())

    def test_worker_activity(self):
        with TemporaryDirectory() as d, patch.object(worker_activity, 'MARKER', Path(d)/'activity.json'):
            self.assertEqual(worker_activity.observation()['status'], 'not_observed')
            with self.assertLogs('rag.operations', level='INFO'):
                self.assertTrue(worker_activity.observed_tick('agent', lambda: True))
            self.assertEqual(worker_activity.observation()['state'], 'idle')
            self.assertEqual(worker_activity.observation(now=10**10)['status'], 'stale')

    def test_worker_failure_preserved(self):
        with TemporaryDirectory() as d, patch.object(worker_activity, 'MARKER', Path(d)/'activity.json'):
            with self.assertLogs('rag.operations', level='INFO') as logs:
                with self.assertRaisesRegex(RuntimeError, 'secret'):
                    worker_activity.observed_tick('agent', lambda: (_ for _ in ()).throw(RuntimeError('secret')))
            self.assertNotIn('secret', ''.join(logs.output))
            self.assertIsNone(_context.get())
