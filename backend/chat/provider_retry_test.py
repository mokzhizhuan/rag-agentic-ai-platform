import json
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from chat.models import ChatMessage
from chat.providers import ChatBusyError, ChatProviderError, stream_generate
from core.authentication import TokenUser
from knowledge import route_health


class Reply:
    def __init__(self, status=200, lines=(), headers=None):
        self.status_code, self.lines, self.headers, self.closed = status, lines, headers or {}, False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def iter_lines(self):
        for line in self.lines:
            if isinstance(line, Exception):
                raise line
            yield line


def text(value):
    return b'data: ' + json.dumps({'choices': [{'delta': {'content': value}}]}).encode()


class HostedRetryTests(SimpleTestCase):
    def setUp(self):
        route_health.default_health.cache_clear()
        self.addCleanup(route_health.default_health.cache_clear)
        for target, value in (('chat.providers.hosted_text_key', 'k'), ('chat.providers.time.sleep', None)):
            p = patch(target, return_value=value); p.start(); self.addCleanup(p.stop)

    def run_with(self, *replies, provider='groq'):
        with patch('chat.providers.requests.post', side_effect=replies) as post:
            try:
                return ''.join(stream_generate('hello', [], [], provider)), post.call_count
            except ChatProviderError as exc:
                return exc, post.call_count

    def test_refusal_is_retried_once(self):
        self.assertEqual(self.run_with(Reply(429), Reply(lines=[text('ok'), b'data: [DONE]'])), ('ok', 2))
        error, calls = self.run_with(Reply(429), Reply(429), provider='mistral')
        self.assertIsInstance(error, ChatBusyError)
        self.assertEqual(calls, 2)

    def test_repeated_refusals_rest_the_provider_only(self):
        self.run_with(Reply(503), Reply(503))
        error, calls = self.run_with(Reply(lines=[text('ok')]))
        self.assertIsInstance(error, ChatBusyError)
        self.assertEqual(calls, 0)
        self.assertEqual(self.run_with(Reply(lines=[text('ok')]), provider='mistral'), ('ok', 1))

    def test_long_retry_after_is_not_waited_for(self):
        self.assertEqual(self.run_with(Reply(429, headers={'Retry-After': '60'}))[1], 1)
        self.assertEqual(self.run_with(Reply(lines=[text('ok')]))[1], 0)

    def test_nothing_is_repeated_after_visible_text_or_a_bad_key(self):
        import requests
        self.assertEqual(self.run_with(Reply(lines=[text('half'), requests.ConnectionError()]))[1], 1)
        self.assertEqual(self.run_with(Reply(401))[1], 1)

    def test_leaving_early_closes_the_upstream(self):
        reply = Reply(lines=[text('a'), text('b')])
        with patch('chat.providers.requests.post', return_value=reply):
            stream = stream_generate('hello', [], [], 'groq')
            next(stream)
            stream.close()
        self.assertTrue(reply.closed)


class PartialAnswerTests(TestCase):
    def ask(self, *parts):
        def tokens(*args, **kwargs):
            yield from parts
            raise ChatProviderError('stopped')
        client = APIClient()
        client.force_authenticate(user=TokenUser({'sub': 'partial-a'}))
        with patch('chat.views.stream_with_engine', tokens), patch('chat.views.record') as record, \
                patch('chat.views.plan_auto', return_value='general'):
            response = client.post('/api/chat/ask-stream/', dict(question='What is a vector?', mode='auto', engine='custom',
                                                                 provider='ollama'), format='json')
            body = b''.join(response.streaming_content).decode()
        return body, record

    def test_partial_text_is_labelled_and_never_saved(self):
        body, record = self.ask('A vector is ')
        self.assertIn('"code": "partial_answer"', body)
        self.assertFalse(ChatMessage.objects.exists())
        self.assertEqual(record.call_args.args[4]['reason'], 'partial_answer')
        self.assertIn('"code": "provider_unavailable"', self.ask()[0])
