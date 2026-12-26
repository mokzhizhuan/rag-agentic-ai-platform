"""Offline document completion tests; no inference or network calls."""
import json
import os
import unittest
from unittest.mock import patch, MagicMock
from contextlib import nullcontext
from chat import providers
from artifacts import longform, generator
from knowledge.route_health import default_health


class DocumentCompletionTests(unittest.TestCase):
    def setUp(self):
        default_health.cache_clear()
        self.addCleanup(default_health.cache_clear)

    def stream(self, events, provider='ollama', **kwargs):
        response = MagicMock()
        response.ok = True
        response.status_code = 200
        response.iter_lines.return_value = iter(events)
        with patch.object(providers, 'local_call', return_value=nullcontext()), patch.object(providers, 'local_post', return_value=nullcontext(response)) as post, patch.object(providers.requests, 'post', return_value=nullcontext(response)) as remote, patch.object(providers, 'get_openai_api_key', return_value='offline-test'), patch.dict(os.environ, {'OLLAMA_MAX_TOKENS':'180'}):
            result = ''.join(providers.stream_generate('Test', [], [], provider, **kwargs))
            return result, (post if provider == 'ollama' else remote).call_args.kwargs['json']

    def event(self, reason='stop', done=True):
        return json.dumps({'message':{'content':'Finished.'},'done':done,'done_reason':reason}).encode()

    def test_default_chat_budget_preserved(self):
        text, payload = self.stream([self.event('length')])
        self.assertEqual(text, 'Finished.')
        self.assertEqual(payload['options']['num_predict'], 180)

    def test_artifact_budget(self):
        text, payload = self.stream([self.event()], output_tokens=768, require_complete=True)
        self.assertEqual(text, 'Finished.')
        self.assertEqual(payload['options']['num_predict'], 768)

    def test_ollama_length_rejected(self):
        with self.assertRaises(providers.ChatCompletionError):
            self.stream([self.event('length')], require_complete=True)

    def test_ollama_missing_terminal_rejected(self):
        with self.assertRaises(providers.ChatCompletionError):
            self.stream([self.event(done=False)], require_complete=True)

    def test_openai_length_rejected(self):
        event = b'data: {"choices":[{"delta":{"content":"Partial"},"finish_reason":"length"}]}'
        with self.assertRaises(providers.ChatCompletionError):
            self.stream([event,b'data: [DONE]'], 'openai', require_complete=True)

    def test_openai_stop_accepted(self):
        event = b'data: {"choices":[{"delta":{"content":"Finished."},"finish_reason":"stop"}]}'
        text, payload = self.stream([event,b'data: [DONE]'], 'openai', require_complete=True, output_tokens=512)
        self.assertEqual(text, 'Finished.')
        self.assertEqual(payload['max_completion_tokens'], 512)

    def test_groq_uses_low_reasoning_for_strict_reports_only(self):
        events = [
            b'data:{"choices":[{"delta":{"content":"Finished."},"finish_reason":"stop"}]}',
            b'data: [DONE]',
        ]
        with patch.object(providers, 'hosted_text_key', return_value='offline-test'), patch.dict(
                os.environ, {'GROQ_CHAT_MODEL': 'openai/gpt-oss-20b'}):
            text, payload = self.stream(events, 'groq', require_complete=True, output_tokens=1024)
            _, chat_payload = self.stream(events, 'groq')
        self.assertEqual(text, 'Finished.')
        self.assertEqual(payload['reasoning_effort'], 'low')
        self.assertEqual(payload['max_completion_tokens'], 1024)
        self.assertNotIn('reasoning_effort', chat_payload)

    def test_openrouter_report_uses_complete_json_and_chat_still_streams(self):
        response = MagicMock(status_code=200)
        response.json.return_value = {
            'choices': [{'message': {'content': 'Complete section.'}, 'finish_reason': 'stop'}],
        }
        with patch.object(providers, 'hosted_text_key', return_value='offline-test'), patch.dict(
            os.environ, {'OPENROUTER_CHAT_MODEL': 'openrouter/free'},
        ):
            with patch.object(providers.requests, 'post', return_value=nullcontext(response)) as post:
                parts = list(providers.stream_generate(
                    'Write a report', [], [], 'openrouter', require_complete=True, output_tokens=1024,
                ))
            chat, chat_payload = self.stream([
                b'data: {"choices":[{"delta":{"content":"Hello."}}]}',
                b'data: [DONE]',
            ], 'openrouter')

        self.assertEqual(parts, ['Complete section.'])
        self.assertFalse(post.call_args.kwargs['json']['stream'])
        self.assertEqual(post.call_args.kwargs['json']['max_tokens'], 1024)
        self.assertEqual(post.call_args.kwargs['json']['models'], [
            'google/gemma-4-31b-it:free', 'openai/gpt-oss-20b:free',
        ])
        self.assertNotIn('model', post.call_args.kwargs['json'])
        response.iter_lines.assert_not_called()
        self.assertEqual(chat, 'Hello.')
        self.assertTrue(chat_payload['stream'])
        self.assertEqual(chat_payload['model'], 'openrouter/free')

    def test_openrouter_report_respects_explicit_model_and_shows_safe_error(self):
        response = MagicMock(status_code=200)
        response.json.return_value = {
            'choices': [{'finish_reason': 'error', 'message': {'content': 'Private upstream detail'}}],
        }
        with patch.object(providers, 'hosted_text_key', return_value='offline-test'), patch.object(
            providers.requests, 'post', return_value=nullcontext(response),
        ) as post, patch.dict(os.environ, {'OPENROUTER_CHAT_MODEL': 'custom/model:free'}):
            with self.assertRaisesRegex(longform.LongformError, r'^OpenRouter reported a generation error\.$'):
                longform._ask('Write a report', 'openrouter', system='Test', output_tokens=1024)
        self.assertEqual(post.call_args.kwargs['json']['model'], 'custom/model:free')
        self.assertNotIn('models', post.call_args.kwargs['json'])

    def test_openrouter_429_reports_retry_hint_without_repeating_request(self):
        for header, expected in [
            ('45', 'Retry in 45 seconds.'),
            ('', 'Check your OpenRouter account limits'),
            ('invalid', 'Check your OpenRouter account limits'),
        ]:
            with self.subTest(header=header):
                default_health.cache_clear()  # Each case is a fresh provider, not one still resting.
                response = MagicMock(status_code=429, headers={'Retry-After': header})
                with patch.object(providers, 'hosted_text_key', return_value='offline-test'), patch.object(
                    providers.requests, 'post', return_value=nullcontext(response),
                ) as post:
                    with self.assertRaisesRegex(providers.ChatProviderError, expected):
                        list(providers.stream_generate('Test', [], [], 'openrouter', require_complete=True))
                post.assert_called_once()
                response.json.assert_not_called()

    def test_openrouter_report_rejects_incomplete_responses(self):
        cases = [
            ({'choices': [{'finish_reason': 'length'}]}, providers.ChatOutputLimitError),
            ({'choices': [{'message': {'content': 'Partial'}}]}, providers.ChatCompletionError),
            ({'choices': [{'finish_reason': 'stop', 'message': {'content': ''}}]}, providers.ChatCompletionError),
            ({'choices': [{'finish_reason': 'stop', 'message': {'refusal': 'Declined'}}]}, providers.ChatCompletionError),
            ({'error': {'message': 'Provider error'}}, providers.ChatCompletionError),
        ]
        response = MagicMock(status_code=200)
        with patch.object(providers, 'hosted_text_key', return_value='offline-test'), patch.object(
            providers.requests, 'post', return_value=nullcontext(response),
        ):
            for result, error in cases:
                with self.subTest(result=result):
                    response.json.return_value = result
                    with self.assertRaises(error):
                        list(providers.stream_generate('Test', [], [], 'openrouter', require_complete=True))
            response.json.side_effect = providers.requests.exceptions.ChunkedEncodingError('interrupted')
            with self.assertRaises(providers.ChatCompletionError):
                list(providers.stream_generate('Test', [], [], 'openrouter', require_complete=True))

    def test_hosted_report_retries_token_limit_and_validates_wrapped_outline(self):
        wrapped_outline = 'Outline follows:\n```json\n{"title":"Report","sections":["Scope"]}\n```'
        body = 'Complete sentence. ' * 12
        with patch.object(longform, '_ask', side_effect=[
                longform.LongformOutputLimitError('outline limit'), wrapped_outline,
                longform.LongformOutputLimitError('section limit'), body]) as ask:
            title, sections = longform.generate_report_sections('Create a detailed report.', 'openrouter')
        self.assertEqual(title, 'Report')
        self.assertEqual(sections[0]['body'], body.strip())
        self.assertEqual([c.kwargs['output_tokens'] for c in ask.call_args_list], [768, 1280, 1024, 1536])

    def test_ambiguous_hosted_outline_is_rejected(self):
        with self.assertRaises(ValueError):
            longform._read_report_outline('First {"title":"A"} and {"title":"B"}', allow_wrapped=True)

    def test_openai_missing_done_rejected(self):
        event = b'data: {"choices":[{"delta":{"content":"Finished."},"finish_reason":"stop"}]}'
        with self.assertRaises(providers.ChatCompletionError):
            self.stream([event], 'openai', require_complete=True)

    def test_interrupted_response_body_is_retryable_only_for_strict_calls(self):
        interruption = providers.requests.exceptions.ChunkedEncodingError
        for provider in ('ollama', 'openai'):
            with self.subTest(provider=provider):
                response = MagicMock()
                response.ok = True
                response.status_code = 200
                response_context = MagicMock()
                response_context.__enter__.return_value = response
                if provider == 'ollama':
                    patches = (
                        patch.object(providers, 'local_call', return_value=nullcontext()),
                        patch.object(providers, 'local_post', return_value=response_context),
                    )
                else:
                    patches = (
                        patch.object(providers.requests, 'post', return_value=response_context),
                        patch.object(providers, 'get_openai_api_key', return_value='offline-test'),
                    )
                with patches[0], patches[1], patch.object(providers.log, 'exception'):
                    response.iter_lines.side_effect = interruption('interrupted body')
                    with self.assertRaises(providers.ChatCompletionError):
                        ''.join(providers.stream_generate(
                            'Test', [], [], provider, output_tokens=768, require_complete=True))
                    response.iter_lines.side_effect = interruption('interrupted body')
                    with self.assertRaises(providers.ChatProviderError):
                        ''.join(providers.stream_generate('Test', [], [], provider))

    def test_invalid_budget(self):
        with self.assertRaises(providers.ChatProviderError):
            self.stream([], output_tokens=2049)

    def test_short_markdown_routes_without_outline(self):
        with patch.object(longform, '_ask', return_value='Cedar uses Keycloak and PostgreSQL.') as ask:
            fmt, data = generator.create_artifact('Write a short report. Maximum 50 words.', 'ollama', 'markdown')
        self.assertEqual(fmt, 'markdown')
        self.assertIn(b'PostgreSQL', data)
        self.assertEqual(ask.call_count, 1)
        from artifacts.naming import capture_generated_title, generated_filename
        with capture_generated_title() as captured, patch.object(longform, '_ask', return_value='ARTIFACT_TITLE: Project Cedar Summary\nCedar uses Keycloak today.') as ask:
            fmt, data = generator.create_artifact('Write a short summary. Exactly 4 words.', 'ollama', 'text')
        self.assertEqual(data, b'Cedar uses Keycloak today.\n')
        self.assertEqual(captured, ['Project Cedar Summary'])
        self.assertEqual(generated_filename('Write a short summary', 'txt', binary=data, title=captured[0]), 'Project Cedar Summary.txt')
        self.assertEqual(ask.call_count, 1)
        self.assertIn('ARTIFACT_TITLE:', ask.call_args.args[0])
        with capture_generated_title() as captured, patch.object(longform, '_ask', return_value='Cedar uses Keycloak today.') as ask:
            fmt, data = generator.create_artifact('Write a short Project Cedar summary. Exactly 4 words.', 'ollama', 'text')
        self.assertEqual(data, b'Cedar uses Keycloak today.\n')
        self.assertEqual(captured, [])
        self.assertEqual(ask.call_count, 1)
        with capture_generated_title() as captured, patch.object(longform, '_ask', side_effect=['ARTIFACT_TITLE: Wrong Draft\nToo short.', 'ARTIFACT_TITLE: Correct Draft\nCedar uses Keycloak today.']):
            fmt, data = generator.create_artifact('Write a short summary. Exactly 4 words.', 'ollama', 'text')
        self.assertEqual(captured, ['Correct Draft'])
        self.assertEqual(data, b'Cedar uses Keycloak today.\n')
        with capture_generated_title() as captured, patch.object(longform, '_ask', return_value='ARTIFACT_TITLE: One\nARTIFACT_TITLE: Two\nCedar uses Keycloak today.'):
            with self.assertRaises(generator.ArtifactGenerationError):
                generator.create_artifact('Write a short summary. Exactly 4 words.', 'ollama', 'text')
        self.assertEqual(captured, [])


    def test_short_word_limit_retries_and_fails(self):
        with patch.object(longform, '_ask', return_value='Too many words for this limit.') as ask:
            with self.assertRaises(generator.ArtifactGenerationError):
                generator.create_artifact('Maximum 2 words.', 'ollama', 'text')
        self.assertEqual(ask.call_count, 2)

    def test_large_short_report_uses_bounded_section_generation(self):
        prompt = 'Create a short report with exactly 300 words.'
        body = 'word ' * 297 + 'complete.'
        with patch.object(longform, '_ask', side_effect=[
                '{"title":"Report","sections":["Scope"]}', body]) as ask:
            fmt, data = generator.create_artifact(prompt, 'ollama', 'markdown')
        self.assertEqual(fmt, 'markdown')
        self.assertEqual(ask.call_count, 2)
        self.assertIn('Return one JSON object', ask.call_args_list[0].args[0])

        with patch.object(longform, '_ask') as ask:
            with self.assertRaises(longform.LongformError):
                longform.generate_short_report(prompt, 'ollama')
        ask.assert_not_called()

    def test_pdf_table_repair_retries_over_remaining_report_budget(self):
        from artifacts.pdf_table_requirements import ensure_pdf_tables
        prompt = 'Create a report with a table.'
        sections = [{'heading': 'Findings', 'body': 'Existing facts. ' * 10}]
        oversized = (
            'A lengthy introduction with several additional words.\n'
            '| Extensive Field Name | Detailed Description |\n'
            '|---|---|\n'
            '| Item A | Explanation |\n| Item B | Explanation |')
        within_budget = (
            '| Extensive Field Name | Detailed Description |\n'
            '|---|---|\n'
            '| Item A | Explanation |\n| Item B | Explanation |')
        with patch.object(longform, '_ask', side_effect=[oversized, within_budget]) as ask:
            result = ensure_pdf_tables(
                prompt, sections, 'ollama',
                ask=lambda *args, **kwargs: longform._ask(*args, **kwargs),
                report_title='Report', max_report_words=23)
        self.assertEqual(ask.call_count, 2)
        self.assertIn('Detailed Description', result[0]['body'])
        self.assertIn('remaining word budget', ask.call_args_list[1].args[0])

    def test_pdf_table_repair_accepts_compact_table_within_word_budget(self):
        from artifacts.pdf_table_requirements import ensure_pdf_tables
        compact_table = 'A | B\n--- | ---\nx | 1\ny | 2'
        sections = [{'heading': 'Findings', 'body': 'Existing facts. ' * 10}]
        result = ensure_pdf_tables(
            'Create a report with a table.', sections, 'ollama',
            ask=lambda *_args, **_kwargs: compact_table,
            report_title='Report', max_report_words=14)
        self.assertEqual(result[0]['body'], compact_table)

    def test_pdf_table_repair_retries_after_incomplete_response(self):
        from artifacts.pdf_table_requirements import ensure_pdf_tables
        prompt = 'Create a report with a table.'
        sections = [{'heading': 'Findings', 'body': 'Existing facts. ' * 10}]
        candidate = ('Existing facts are preserved.\n| Field | Description |\n|---|---|\n'
                     '| Item A | Explanation |\n| Item B | Explanation |')
        with patch.object(longform, '_ask', side_effect=[
                longform.LongformError('Model response was incomplete.'), candidate]) as ask:
            result = ensure_pdf_tables(
                prompt, sections, 'ollama',
                ask=lambda *args, **kwargs: longform._ask(*args, **kwargs))
        self.assertEqual(ask.call_count, 2)
        self.assertIn('| Item B |', result[0]['body'])

        with patch.object(longform, '_ask', side_effect=[
                longform.LongformError('Model response was incomplete.'),
                longform.LongformError('Model response was incomplete.')]) as ask:
            with self.assertRaises(ValueError):
                ensure_pdf_tables(
                    prompt, sections, 'ollama',
                    ask=lambda *args, **kwargs: longform._ask(*args, **kwargs))
        self.assertEqual(ask.call_count, 2)

    def test_section_regenerates_incomplete(self):
        outline = '{"title":"Report","sections":["Scope"]}'
        with patch.object(longform, '_ask', side_effect=[outline, 'Incomplete sentence ' * 10, 'Complete sentence. ' * 10]) as ask:
            _, sections = longform.generate_report_sections('A detailed report', 'ollama')
        self.assertTrue(sections[0]['body'].endswith('.'))
        self.assertEqual(ask.call_count, 3)

    def test_truncated_section_retry_preserves_token_budget(self):
        outline = '{"title":"Report","sections":["Scope"]}'
        body = 'Complete sentence. ' * 10
        try:
            raise providers.ChatCompletionError('interrupted response')
        except providers.ChatCompletionError as provider_error:
            truncated = longform.LongformError('Model response was incomplete.')
            truncated.__cause__ = provider_error
        with patch.object(longform, '_ask', side_effect=[outline, truncated, body]) as ask:
            longform.generate_report_sections('A detailed report', 'ollama')
        self.assertEqual(
            [call.kwargs['output_tokens'] for call in ask.call_args_list],
            [512, 768, 768])

    def test_section_exhaustion_fails_closed(self):
        outline = '{"title":"Report","sections":["Scope"]}'
        with patch.object(longform, '_ask', side_effect=[outline]+['Incomplete sentence ' * 10]*3):
            with self.assertRaises(longform.LongformError):
                longform.generate_report_sections('A detailed report', 'ollama')

    def test_short_exact_count(self):
        with patch.object(longform, '_ask', side_effect=['Too short.', 'Cedar uses Keycloak today.']):
            result = longform.generate_short_report('Exactly 4 words.', 'ollama')
        self.assertEqual(len(result.split()), 4)

    def test_under_limit_excludes_boundary(self):
        self.assertEqual(longform.report_word_limit('Under 50 words'), 49)
        with self.assertRaises(longform.LongformError):
            longform._check_report_length('Under 2 words.', 'Two words.')

    def test_long_text_report_routes_to_checked_sections(self):
        with patch.object(longform, '_ask', side_effect=['{"title":"Cedar","sections":["Scope"]}', 'Complete sentence. ' * 10]):
            fmt, data = generator.create_artifact('Create a detailed report.', 'ollama', 'text')
        self.assertEqual(fmt, 'text')
        self.assertIn(b'Cedar', data)

    def test_section_budget_and_strict_completion_enabled(self):
        outline = '{"title":"Report","sections":["Scope"]}'
        with patch.object(longform, 'stream_generate', side_effect=[[outline], ['Complete sentence. ' * 10]]) as stream:
            longform.generate_report_sections('A detailed report', 'ollama')
        self.assertEqual([x.kwargs['output_tokens'] for x in stream.call_args_list], [512,768])
        self.assertTrue(all(x.kwargs['require_complete'] for x in stream.call_args_list))

        responses = [[outline], None, ['Complete sentence. ' * 10]]
        def partial_then_retry(*_args, **_kwargs):
            response = responses.pop(0)
            if response is None:
                yield 'Partial text that must not be used'
                raise providers.ChatCompletionError('truncated')
            yield from response

        with patch.object(longform, 'stream_generate', side_effect=partial_then_retry) as stream:
            _, sections = longform.generate_report_sections('A detailed report', 'ollama')
        self.assertEqual(stream.call_count, 3)
        self.assertNotIn('Partial text', sections[0]['body'])
        self.assertEqual(sections[0]['body'], ('Complete sentence. ' * 10).strip())

    def test_range_word_limits(self):
        for prompt in ('150-250 words', '150–250 words', 'between 150 and 250 words'):
            self.assertEqual(longform._report_word_bounds(prompt), (150, 250))
        for length in (149, 251):
            with self.assertRaises(longform.LongformError):
                longform._check_report_length('150–250 words', 'word ' * length)
        for length in (150, 250):
            longform._check_report_length('150–250 words', 'word ' * length)

    def test_numbered_heading_validation(self):
        from artifacts.document_quality import (
            normalize_sections, DocumentQualityError, section_heading_key,
            markdown_heading_levels,
        )
        self.assertEqual(section_heading_key('2026 Project Overview'), '2026 project overview')
        self.assertEqual(section_heading_key('1. Scope'), 'scope')
        self.assertEqual(section_heading_key('2.1 Scope'), 'scope')
        self.assertEqual(section_heading_key('2 Scope'), '2 scope')
        self.assertEqual(section_heading_key('2 Tier Architecture'), '2 tier architecture')
        self.assertEqual(section_heading_key('3 Tier Architecture'), '3 tier architecture')
        body = 'Complete sentence. ' * 8
        for names in (['1', '2'], ['1. Scope', '2. Scope']):
            with self.assertRaises(DocumentQualityError):
                normalize_sections('Report', [{'heading': n, 'body': body} for n in names])
        _, numbered = normalize_sections('Report', [
            {'heading': '1 Scope', 'body': body},
            {'heading': '2 Context', 'body': body},
        ])
        self.assertEqual([section['heading'] for section in numbered], ['1 Scope', '2 Context'])
        _, tiers = normalize_sections('Report', [
            {'heading': '2 Tier Architecture', 'body': body},
            {'heading': '3 Tier Architecture', 'body': body},
        ])
        self.assertEqual(len(tiers), 2)
        _, numbered_tiers = normalize_sections('Report', [
            {'heading': '1 Tier Architecture', 'body': body},
            {'heading': '2 Tier Architecture', 'body': body},
        ])
        self.assertEqual(len(numbered_tiers), 2)
        self.assertEqual(markdown_heading_levels('- Item\n---\n'), [])
        self.assertEqual(
            markdown_heading_levels('````\n## Fenced\n```\n## Still fenced\n````\n### Detail'),
            [3])
        self.assertEqual(markdown_heading_levels('Unexpected\n---'), [2])
        self.assertEqual(markdown_heading_levels('Risk | Mitigation\n---'), [2])
        self.assertEqual(markdown_heading_levels('2 Tier Architecture\n---'), [2])
        table = '| Risk | Mitigation |\n|---|---|\n|High|Review|\n|Low|Monitor|'
        self.assertEqual(markdown_heading_levels(table), [])
        from artifacts.pdf_table_requirements import count_tables
        self.assertEqual(count_tables(table), 1)
        self.assertEqual(count_tables('Arbitrary prose | with a pipe'), 0)

    def test_compact_markdown_table_is_substantive_but_pipe_prose_is_not(self):
        from artifacts.document_quality import normalize_sections, DocumentQualityError
        table = '| A | B |\n|---|---|\n|x|1|\n|y|2|'
        _, sections = normalize_sections('Report', [{'heading': 'Data', 'body': table}])
        self.assertEqual(sections[0]['body'], table)
        with self.assertRaises(DocumentQualityError):
            normalize_sections('Report', [{'heading': 'Data', 'body': 'Status is good |'}])

    def test_bare_numbered_tier_outline_is_not_collapsed_during_planning(self):
        outline = '{"title":"Report","sections":["1 Tier Architecture","2 Tier Architecture"]}'
        body = 'Complete sentence. ' * 10
        with patch.object(longform, '_ask', side_effect=[outline, body, body]) as ask:
            _, sections = longform.generate_report_sections('Create an architecture report', 'ollama')
        self.assertEqual([section['heading'] for section in sections],
                         ['1 Tier Architecture', '2 Tier Architecture'])
        self.assertEqual(ask.call_count, 3)

    def test_invalid_outline_retried_before_sections(self):
        bad = '{"title":"Report","sections":[1,2]}'
        duplicate = '{"title":"Report","sections":["1. Scope","2. Scope"]}'
        valid = '{"title":"Report","sections":["Scope"]}'
        with patch.object(longform, '_ask', side_effect=[bad, duplicate, valid, 'Complete sentence. ' * 10]) as ask:
            _, sections = longform.generate_report_sections('Detailed report', 'ollama')
        self.assertEqual([x['heading'] for x in sections], ['Scope'])
        self.assertEqual(ask.call_count, 4)

    def test_invalid_outline_exhaustion(self):
        with patch.object(longform, '_ask', return_value='{"title":"Report","sections":["1","2"]}') as ask:
            with self.assertRaises(longform.LongformError):
                longform.generate_report_sections('Detailed report', 'ollama')
        self.assertEqual(ask.call_count, 3)

    def test_outline_with_too_little_body_budget_is_retried(self):
        prompt = 'Create a report with exactly one section. Maximum 7 words.'
        too_large = '{"title":"Very Long Report","sections":["Extremely Long Heading"]}'
        compact = '{"title":"Report","sections":["Scope"]}'
        body = 'Complete sentence.'
        with patch.object(longform, '_ask', side_effect=[too_large, compact, body]) as ask:
            longform.generate_report_sections(prompt, 'ollama')
        self.assertEqual(ask.call_count, 3)
        self.assertIn('Shorten the report title or generated headings', ask.call_args_list[1].args[0])

    def test_reference_context_does_not_change_report_constraints(self):
        original = 'Create a report with exactly one section. 20–35 words.'
        augmented = original + '\nReference material says exactly three sections.'
        outline = '{"title":"Cedar","sections":["Scope"]}'
        body = 'Complete sentence. ' * 12
        with patch.object(longform, '_ask', side_effect=[outline, body]) as ask:
            fmt, data = generator.create_artifact(
                augmented, 'ollama', 'markdown', constraint_prompt=original)
        self.assertEqual(fmt, 'markdown')
        self.assertEqual(data.count(b'\n## '), 1)
        self.assertIn('Reference material says exactly three sections.', ask.call_args_list[-1].args[0])

    def test_setext_top_level_heading_retries_but_h3_is_allowed(self):
        prompt = 'Create a report with exactly one section. 20–50 words.'
        outline = '{"title":"Report","sections":["Scope"]}'
        body = 'Complete sentence. ' * 12
        setext = 'Extra heading\n---\n' + body
        with patch.object(longform, '_ask', side_effect=[outline, setext, body]) as ask:
            longform.generate_report_sections(prompt, 'ollama')
        self.assertEqual(ask.call_count, 3)

        with patch.object(longform, '_ask', side_effect=[outline, '### Detail\n' + body]) as ask:
            _, sections = longform.generate_report_sections(prompt, 'ollama')
        self.assertEqual(ask.call_count, 2)
        self.assertIn('### Detail', sections[0]['body'])

    def test_short_pdf_reserves_template_words_and_accepts_one_word_body(self):
        prompt = 'Write a short report as PDF. Exactly 4 words.'
        with patch.object(longform, '_ask', return_value='Approved.') as ask:
            fmt, data = generator.create_artifact(prompt, 'ollama', 'pdf')
        self.assertEqual(fmt, 'pdf')
        self.assertTrue(data.startswith(b'%PDF'))
        self.assertIn('exactly 1 words', ask.call_args.args[0])

    def test_explicit_six_section_report_word_budget(self):
        prompt = ('Create a structured report with exactly six numbered sections:\n'
                  '1. Project Overview\n2. Authentication Service\n3. Database\n'
                  '4. Equipment Unit Price\n5. Information Limitations\n6. Conclusion\n'
                  'Complete all six sections in 150–250 words.')
        headings = longform._explicit_section_names(prompt, 6)
        # Offline synthetic responses exercise structure and length, not model factual quality.
        body = 'Complete sentence. ' * 13
        with patch.object(longform, '_ask', side_effect=['{"title":"Project Cedar","sections":[1,2]}'] + [body]*6) as ask:
            fmt, data = generator.create_artifact(prompt, 'ollama', 'markdown')
        self.assertEqual(fmt, 'markdown')
        text = data.decode()
        self.assertEqual([line[3:] for line in text.splitlines() if line.startswith('## ')], headings)
        count = len(' '.join(line.lstrip('# ').strip() for line in text.splitlines()).split())
        self.assertTrue(150 <= count <= 250)
        self.assertEqual(ask.call_count, 7)
        self.assertTrue(all('Approximately 300 words' not in c.args[0] for c in ask.call_args_list[1:]))

    def test_section_budget_retry(self):
        prompt = 'Create a detailed report with exactly one section. 20–35 words.'
        valid = 'Complete sentence. ' * 12
        too_long = 'Complete sentence. ' * 30
        with patch.object(longform, '_ask', side_effect=['{"title":"Report","sections":["Scope"]}', too_long, valid]) as ask:
            title, sections = longform.generate_report_sections(prompt, 'ollama')
        self.assertEqual(ask.call_count, 3)
        self.assertEqual(len((' '.join([title, sections[0]['heading'], sections[0]['body']])).split()), 26)

    def test_explicit_section_structure_rejects_unexpected_heading(self):
        prompt = 'Create a report with exactly one section. 20–50 words.'
        bad = '## Extra heading\n' + 'Complete sentence. ' * 12
        valid = 'Complete sentence. ' * 12
        with patch.object(longform, '_ask', side_effect=['{"title":"Report","sections":["Scope"]}', bad, valid]) as ask:
            _, sections = longform.generate_report_sections(prompt, 'ollama')
        self.assertEqual(ask.call_count, 3)
        self.assertNotIn('## Extra heading', sections[0]['body'])

    def test_explicit_sections_do_not_use_short_route(self):
        self.assertFalse(longform.is_short_report('Short report with exactly two sections. Maximum 150 words.'))



class ProgressMilestoneTests(unittest.TestCase):
    def test_running_job_serializes_progress(self):
        from artifacts.job_views import _job_record
        from types import SimpleNamespace
        from datetime import datetime, timezone
        job = SimpleNamespace(id=1, status='running', stage='Generating', percent=45,
                              artifact_id=None, error='', cancel_requested=False,
                              created_at=datetime.now(timezone.utc), started_at=None, finished_at=None)
        self.assertEqual(_job_record(job)['percent'], 45)

    def test_only_completed_job_can_show_100(self):
        from artifacts.job_views import _job_record
        from types import SimpleNamespace
        from datetime import datetime, timezone
        job = SimpleNamespace(id=1, status='running', stage='Generating', percent=100,
                              artifact_id=None, error='', cancel_requested=False,
                              created_at=datetime.now(timezone.utc), started_at=None, finished_at=None)
        for status in ('running', 'queued', 'failed', 'cancelled'):
            job.status = status
            self.assertEqual(_job_record(job)['percent'], 99)
        job.status = 'completed'
        self.assertEqual(_job_record(job)['percent'], 100)

    def test_progress_monotonic_bounded_and_reset(self):
        from artifacts.progress import bind_progress, reset_progress, report_progress
        events = []
        token = bind_progress(lambda stage, percent: events.append((stage, percent)))
        try:
            for percent in (15, 45, 12, 100):
                report_progress('x' * 200, percent)
        finally:
            reset_progress(token)
        report_progress('outside', 70)
        self.assertEqual([p for _, p in events], [15, 45, 45, 99])
        self.assertTrue(all(len(stage) == 140 for stage, _ in events))

    def test_twelve_section_progress(self):
        from artifacts.progress import bind_progress, reset_progress
        events = []
        token = bind_progress(lambda stage, percent: events.append((stage, percent)))
        try:
            outline = json.dumps({'title':'Report','sections':[f'Section {i}' for i in range(12)]})
            with patch.object(longform, '_ask', side_effect=[outline] + ['Complete sentence. ' * 10] * 12):
                longform.generate_report_sections('Detailed report', 'ollama')
        finally:
            reset_progress(token)
        actual = [p for stage, p in events if stage.startswith('Completed section')]
        self.assertEqual(actual, [15 + i * 75 // 12 for i in range(1, 13)])
        self.assertEqual(events[-1][1], 92)


class ArtifactIntelligenceTests(unittest.TestCase):
    def test_format_intent_not_subject(self):
        cases = {
            'Generate a plain text .txt file about PostgreSQL': 'text',
            'Create a Markdown report about Django': 'markdown',
            'Create a guide about writing programs in Python': 'markdown',
            'Create a report about a file named example.py': 'markdown',
            'Create a report about React as a PDF': 'pdf',
            'Create a report about Python in Python as PDF': 'pdf',
            'Generate calculator.py': 'python',
            'Create a PostgreSQL overview': 'markdown',
            'Write a SQL database query': 'sql',
            'Create a React dashboard': 'typescript',
            'Create an image with text': 'image',
            'Create a Python script to generate a report': 'python',
            'Create a report about Python': 'markdown',
        }
        for prompt, fmt in cases.items():
            with self.subTest(prompt=prompt):
                self.assertEqual(generator.choose_format(prompt, 'auto'), fmt)
        self.assertEqual(generator.choose_format('Generate calculator.py', 'text'), 'text')

    def test_image_generation_and_editing_require_openai(self):
        image_calls = (
            ('Create a cedar illustration', 'image', None),
            ('Create an image of a cedar tree', 'auto', None),
            ('Edit this image', 'image', [('reference.png', b'reference-bytes')]),
        )
        for prompt, requested, references in image_calls:
            with self.subTest(prompt=prompt), \
                    patch.object(generator, '_image') as image, \
                    patch.object(generator, '_image_edit') as image_edit:
                with self.assertRaises(generator.ArtifactGenerationError):
                    generator.create_artifact(prompt, 'ollama', requested, image_references=references)
                image.assert_not_called()
                image_edit.assert_not_called()

        with patch.object(generator, '_image', return_value=b'openai-image') as image, \
                patch.object(generator, '_image_edit', return_value=b'openai-edit') as image_edit:
            self.assertEqual(generator.create_artifact('Create a cedar illustration', 'openai', 'image'),
                             ('image', b'openai-image'))
            self.assertEqual(generator.create_artifact(
                'Edit this image', 'openai', 'image',
                image_references=[('reference.png', b'reference-bytes')]),
                ('image', b'openai-edit'))
        image.assert_called_once()
        image_edit.assert_called_once()

    def test_filename_format_resolution(self):
        from artifacts.naming import FilenameError
        self.assertEqual(generator.resolve_output_format('Create a report', 'auto', 'Cedar.txt'), ('text', 'Cedar.txt'))
        self.assertEqual(generator.resolve_output_format('Create a report', 'pdf', 'Cedar'), ('pdf', 'Cedar.pdf'))
        with self.assertRaises(FilenameError):
            generator.resolve_output_format('Create a report', 'pdf', 'Cedar.txt')

    def test_portable_filename_validation(self):
        from artifacts.naming import validate_filename, FilenameError
        for bad in ('../x.txt', 'a/b.txt', 'a\\b.txt', 'CON.txt', 'COM¹.txt', 'a\x00.txt', 'a\nb.txt', 'a..txt', '\ud800.txt', 'a'*161):
            with self.subTest(bad=repr(bad)), self.assertRaises(FilenameError):
                validate_filename(bad, 'txt')
        self.assertEqual(validate_filename('Project Cedar', 'txt'), 'Project Cedar.txt')

    def test_generated_filename_precedence(self):
        from artifacts.naming import generated_filename, requested_filename
        self.assertEqual(generated_filename('Generate calculator.py', 'py', title='Other title'), 'calculator.py')
        self.assertEqual(generated_filename('Create a report', 'md', binary=b'# Cedar Overview\nBody'), 'Cedar Overview.md')
        self.assertEqual(generated_filename('Create a report', 'pdf', title='Project Cedar'), 'Project Cedar.pdf')
        self.assertEqual(generated_filename('Create a report', 'pdf', supplied='My File.pdf', title='Other'), 'My File.pdf')
        self.assertEqual(generated_filename('Write a short Project Cedar summary.', 'txt'), 'Project Cedar Summary.txt')
        from artifacts.naming import prompt_title
        cases = (
            ('Generate a plain text .txt file containing a Project Cedar summary in a maximum of 50 words. Project Cedar is synthetic.', 'txt', 'Project Cedar summary', 'Project Cedar Summary.txt'),
            ('Create a detailed report explaining RAG architecture', 'pdf', 'RAG architecture report', 'RAG Architecture Report.pdf'),
            ('Write a Python script that calculates employee salaries', 'py', 'employee salaries calculator', 'employee_salaries_calculator.py'),
            ('Create a React dashboard for monitoring IoT sensors', 'tsx', 'IoT sensors monitoring dashboard', 'IoTSensorsMonitoringDashboard.tsx'),
            ('Create an Excel spreadsheet containing monthly expenses', 'xlsx', 'monthly expenses', 'Monthly Expenses.xlsx'),
            ('Create a presentation explaining Keycloak authentication', 'pptx', 'Keycloak authentication', 'Keycloak Authentication.pptx'),
            ('Write an SQL query to retrieve employee records', 'sql', 'employee records', 'employee_records.sql'),
            ('Create a TXT file. Write a Project Cedar summary.', 'txt', 'Project Cedar summary', 'Project Cedar Summary.txt'),
            ('Write a report about Python security', 'md', 'Python security report', 'Python Security Report.md'),
            ('Create a TXT file', 'txt', 'Generated artifact', 'Generated Artifact.txt'),
        )
        for prompt, extension, title, filename in cases:
            with self.subTest(prompt=prompt):
                self.assertEqual(prompt_title(prompt), title)
                self.assertEqual(generated_filename(prompt, extension), filename)
        self.assertEqual(generated_filename('Create a report', 'md', title='Generate a detailed report explaining RAG architecture'), 'RAG Architecture Report.md')
        self.assertEqual(generated_filename('Create a detailed Project Cedar report between 150 and 250 words with exactly six sections', 'md'), 'Project Cedar Report.md')
        self.assertEqual(generated_filename('Create a file named "Project Cedar Summary.txt"', 'txt', title='Other title'), 'Project Cedar Summary.txt')
        self.assertEqual(
            requested_filename('Create a file named "Notes about Cedar.pdf" about Cedar.'),
            'Notes about Cedar.pdf')
        self.assertIsNone(requested_filename('Create a report about "Notes.pdf"'))
        self.assertEqual(
            generated_filename('Create a report', 'pdf', title='ǰournal Notes'),
            'ǰournal Notes.pdf')
        from artifacts.naming import validate_filename
        unicode_source = generated_filename('Create a Python script', 'py', title='İstanbul Guide')
        self.assertEqual(validate_filename(unicode_source, 'py'), unicode_source)
        self.assertEqual(generated_filename('Create a report about Redis', 'md', title='../unsafe'), 'Redis Report.md')
        self.assertEqual(generated_filename('Create a file', 'tsx', binary=b'export default function MonitoringDashboard() { return null; }'), 'MonitoringDashboard.tsx')
        self.assertEqual(generated_filename('Create a file', 'py', binary=b'def salary_calculator(): return 0'), 'salary_calculator.py')
        self.assertEqual(generated_filename('Create monthly expense data', 'xlsx', title='Monthly Expenses'), 'Monthly Expenses.xlsx')
        self.assertEqual(generated_filename('Create a file', 'txt', title='CON'), 'Artifact CON.txt')
        self.assertEqual(generated_filename('Create a report', 'pdf', title='IoT / RAG'), 'Generated Artifact.pdf')
        from artifacts.naming import available_filename, validate_filename, FilenameError
        occupied = {'project cedar summary.txt', 'project cedar summary (2).txt'}
        exists = lambda name: name.casefold() in occupied
        self.assertEqual(available_filename('Project Cedar Summary.txt', exists), 'Project Cedar Summary (3).txt')
        self.assertEqual(available_filename('New Report.txt', exists), 'New Report.txt')
        self.assertEqual(available_filename('salary_calculator.py', lambda name: name == 'salary_calculator.py'), 'salary_calculator_2.py')
        self.assertEqual(available_filename('MonitoringDashboard.tsx', lambda name: name == 'MonitoringDashboard.tsx'), 'MonitoringDashboard_2.tsx')
        longest = 'é' * 88 + '.txt'
        numbered = available_filename(longest, lambda name: name == longest)
        self.assertTrue(numbered.endswith(' (2).txt'))
        self.assertEqual(validate_filename(numbered, 'txt'), numbered)
        with self.assertRaises(FilenameError):
            available_filename('Report.txt', lambda name: True)




    def test_title_capture_is_scoped(self):
        from artifacts.naming import capture_generated_title, record_generated_title
        with capture_generated_title() as first:
            record_generated_title('Cedar')
            with capture_generated_title() as second:
                record_generated_title('Other')
            self.assertEqual(second, ['Other'])
            self.assertEqual(first, ['Cedar'])
        record_generated_title('Outside')
        self.assertEqual(first, ['Cedar'])
        with capture_generated_title() as captured:
            record_generated_title('Project Cedar Summary')
            record_generated_title('Requested report')
        self.assertEqual(captured, ['Project Cedar Summary'])
        with capture_generated_title(enabled=False) as disabled:
            record_generated_title('Ignored')
            with patch.object(longform, '_ask', return_value='Cedar uses Keycloak today.') as ask:
                self.assertEqual(longform.generate_short_report('Exactly 4 words.', 'ollama'), 'Cedar uses Keycloak today.\n')
            self.assertNotIn('ARTIFACT_TITLE:', ask.call_args.args[0])
        self.assertEqual(disabled, [])

    def test_flexible_section_budget(self):
        prompt = 'Create a report with exactly two sections. 20–35 words.'
        outline = '{"title":"Cedar","sections":["Authentication","Context"]}'
        first = 'Keycloak handles user authentication.'
        second = ' '.join(['Complete sentence.']*8)
        with patch.object(longform, '_ask', side_effect=[outline, first, second]) as ask:
            title, sections = longform.generate_report_sections(prompt, 'ollama')
        self.assertEqual(ask.call_count, 3)
        self.assertEqual(sections[0]['body'], first)
        self.assertTrue(20 <= len(' '.join([title]+[s['heading']+' '+s['body'] for s in sections]).split()) <= 35)

    def test_retry_reports_actual_count(self):
        outline = '{"title":"Cedar","sections":["Scope"]}'
        with patch.object(longform, '_ask', side_effect=[outline, 'Complete sentence. '*30, 'Complete sentence. '*12]) as ask:
            longform.generate_report_sections('Create a report with exactly one section. 20–35 words.', 'ollama')
        self.assertIn('60 words', ask.call_args_list[-1].args[0])

    def test_compact_office_rendering(self):
        from artifacts.document_quality import render_word, render_pdf, markdown_document
        sections = [{'heading':'Authentication', 'body':'Keycloak handles authentication.'}]
        self.assertTrue(render_word('Cedar', sections, allow_compact=True).startswith(b'PK'))
        self.assertTrue(render_pdf('Cedar', sections, allow_compact=True).startswith(b'%PDF'))
        self.assertIn(b'Keycloak handles authentication.', markdown_document('Cedar', sections, allow_compact=True))


from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from core.authentication import TokenUser


class ArtifactNamingAPITests(TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = override_settings(MEDIA_ROOT=directory.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.client = APIClient()
        self.client.force_authenticate(user=TokenUser({'sub':'phase1611r-owner-a'}))
        self.other = APIClient()
        self.other.force_authenticate(user=TokenUser({'sub':'phase1611r-owner-b'}))

    def create_file(self, filename='Cedar.txt'):
        from artifacts.models import GeneratedArtifact
        from django.core.files.base import ContentFile
        obj = GeneratedArtifact(owner_sub='phase1611r-owner-a', prompt='Cedar', filename=filename, format='text', provider='ollama', byte_size=5)
        obj.content.save('opaque.txt', ContentFile(b'Cedar'), save=True)
        return obj

    def test_rename_owner_and_storage_integrity(self):
        obj = self.create_file()
        path = obj.content.name
        url = f'/api/artifacts/{obj.pk}/'
        self.assertEqual(self.other.patch(url, {'filename':'Foreign.txt'}, format='json').status_code, 404)
        self.assertIn(APIClient().patch(url, {'filename':'Anon.txt'}, format='json').status_code, (401,403))
        response = self.client.patch(url, {'filename':'Project Cedar.txt'}, format='json')
        self.assertEqual(response.status_code, 200)
        obj.refresh_from_db()
        self.assertEqual(obj.content.name, path)
        self.assertEqual(obj.filename, 'Project Cedar.txt')
        download = self.client.get(url+'download/')
        self.assertEqual(download.status_code, 200)
        self.assertIn('Project Cedar.txt', download['Content-Disposition'])
        self.assertEqual(b''.join(download.streaming_content), b'Cedar')
        download.close()

    def test_rename_invalid_and_duplicate(self):
        obj = self.create_file()
        self.create_file('Other.txt')
        url = f'/api/artifacts/{obj.pk}/'
        for payload in ({'filename':'../bad.txt'}, {'filename':'Cedar.pdf'}, {'filename':'new.txt','owner_sub':'other'}, ['bad']):
            self.assertEqual(self.client.patch(url, payload, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'filename':'other.txt'}, format='json').status_code, 409)
        # Exercise real persistence with mocked local inference. Owner B can
        # independently use the unsuffixed name; no content is overwritten.
        from artifacts.models import GeneratedArtifact
        payload = {'prompt': 'Write a Project Cedar summary', 'provider': 'ollama',
                   'format': 'text', 'filename': 'Cedar.txt'}
        self.create_file('cedar (2).txt')
        with patch('artifacts.views.create_artifact', return_value=('text', b'New Cedar')):
            first = self.client.post('/api/artifacts/', payload, format='json')
            second = self.client.post('/api/artifacts/', payload, format='json')
            foreign = self.other.post('/api/artifacts/', payload, format='json')
        for response, expected in ((first, 'Cedar (3).txt'), (second, 'Cedar (4).txt'), (foreign, 'Cedar.txt')):
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data['artifact']['filename'], expected)
        rows = [GeneratedArtifact.objects.get(pk=r.data['artifact']['id']) for r in (first, second, foreign)]
        self.assertEqual(len({obj.content.name, *(row.content.name for row in rows)}), 4)
        for row in rows:
            with row.content.open('rb') as handle:
                self.assertEqual(handle.read(), b'New Cedar')
        with obj.content.open('rb') as handle:
            self.assertEqual(handle.read(), b'Cedar')

    def test_artifact_constraints_use_original_request(self):
        prompt = 'Create a report with exactly one section. 20–35 words.'
        augmented = prompt + '\nReference context: exactly three sections.'
        with patch('artifacts.views.prepare_references', return_value=(augmented, [])), \
                patch('artifacts.views.create_artifact', return_value=('markdown', b'# Cedar\n')) as create:
            response = self.client.post('/api/artifacts/', {
                'prompt': prompt, 'provider': 'ollama', 'format': 'markdown',
            }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(create.call_args.args[0], augmented)
        self.assertEqual(create.call_args.kwargs['constraint_prompt'], prompt)

    def test_auto_python_script_format_resolves_in_sync_and_queue(self):
        from artifacts.jobs import GenerationJob
        prompt = 'Create a Python script to generate a report.'
        with patch('artifacts.views.create_artifact', return_value=('python', b'print("ok")\n')):
            sync = self.client.post('/api/artifacts/', {
                'prompt': prompt, 'provider': 'ollama', 'format': 'auto',
            }, format='json')
        self.assertEqual(sync.status_code, 201, sync.data)
        self.assertEqual(sync.data['artifact']['format'], 'python')

        with patch('artifacts.job_views.check_generation'):
            queued = self.client.post('/api/artifacts/jobs/', {
                'prompt': prompt, 'provider': 'ollama', 'format': 'auto',
            }, format='json')
        self.assertEqual(queued.status_code, 202, queued.data)
        job = GenerationJob.objects.get(pk=queued.data['job']['id'])
        self.assertEqual(job.output_format, 'python')

    def test_generated_filename_validation_error_is_a_controlled_response(self):
        from artifacts.naming import FilenameError
        with patch('artifacts.views.create_artifact', return_value=('python', b'print("ok")\n')), \
                patch('artifacts.views.generated_filename', side_effect=FilenameError('Invalid generated filename.')):
            response = self.client.post('/api/artifacts/', {
                'prompt': 'Create a Python script.', 'provider': 'ollama', 'format': 'python',
            }, format='json')
        self.assertEqual(response.status_code, 422)
        self.assertIn('Invalid generated filename.', response.data['detail'])

    def test_ollama_image_requests_rejected_but_local_video_still_works(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from artifacts.jobs import GenerationJob
        prompt = 'Create an image of a cedar tree.'
        with patch('artifacts.generator._image') as image, \
                patch('artifacts.generator._image_edit') as image_edit:
            sync = self.client.post('/api/artifacts/', {
                'prompt': prompt, 'provider': 'ollama', 'format': 'auto',
            }, format='json')
            queued = self.client.post('/api/artifacts/jobs/', {
                'prompt': prompt, 'provider': 'ollama', 'format': 'auto',
            }, format='json')
        self.assertEqual(sync.status_code, 400, sync.data)
        self.assertEqual(queued.status_code, 400, queued.data)
        self.assertFalse(GenerationJob.objects.filter(owner_sub='phase1611r-owner-a').exists())
        image.assert_not_called()
        image_edit.assert_not_called()

        still = SimpleUploadedFile('still.png', b'synthetic-still', content_type='image/png')
        with patch('artifacts.views.build_video', return_value=b'local-video') as build_video, \
                patch('artifacts.generator._image') as image, \
                patch('artifacts.generator._image_edit') as image_edit:
            video = self.client.post('/api/artifacts/', {
                'prompt': 'Create a video clip from this still.',
                'provider': 'ollama', 'format': 'video_clip', 'files': [still],
            }, format='multipart')
        self.assertEqual(video.status_code, 201, video.data)
        self.assertEqual(build_video.call_args.args[0], [b'synthetic-still'])
        image.assert_not_called()
        image_edit.assert_not_called()

    def test_queued_filename_and_title(self):
        from artifacts.jobs import GenerationJob
        with patch('artifacts.job_views.check_generation'):
            response = self.client.post('/api/artifacts/jobs/', {'prompt':'Create a Project Cedar report', 'provider':'ollama', 'format':'auto', 'filename':'Cedar.txt'}, format='json')
        self.assertEqual(response.status_code, 202)
        job = GenerationJob.objects.get(pk=response.json()['job']['id'])
        self.assertEqual(job.output_format, 'text')
        self.assertEqual(job.parameters['filename'], 'Cedar.txt')
        self.assertEqual(response.json()['job']['title'], 'Cedar.txt')
        # The completed job displays the real current filename, not the prompt.
        artifact = self.create_file('Project Cedar Summary.txt')
        job.status = 'completed'
        job.artifact_id = artifact.pk
        job.save(update_fields=['status', 'artifact_id'])
        detail = self.client.get(f'/api/artifacts/jobs/{job.pk}/')
        self.assertEqual(detail.json()['job']['title'], 'Project Cedar Summary.txt')
        listed = self.client.get('/api/artifacts/jobs/').json()['jobs']
        self.assertEqual(next(x['title'] for x in listed if x['id'] == job.pk), 'Project Cedar Summary.txt')
        deleted = self.client.delete(f'/api/artifacts/jobs/{job.pk}/')
        self.assertEqual(deleted.json()['job']['title'], 'Project Cedar Summary.txt')
        self.assertEqual(self.other.get(f'/api/artifacts/jobs/{job.pk}/').status_code, 404)
        # A corrupted integer artifact pointer must not disclose a different owner name.
        artifact.owner_sub = 'phase1611r-owner-b'
        artifact.save(update_fields=['owner_sub'])
        self.assertEqual(self.client.get(f'/api/artifacts/jobs/{job.pk}/').json()['job']['title'], 'Cedar.txt')
        deleted = self.client.delete(f'/api/artifacts/jobs/{job.pk}/')
        self.assertEqual(deleted.json()['job']['title'], 'Cedar.txt')
        listed = self.client.get('/api/artifacts/jobs/').json()['jobs']
        self.assertEqual(next(x['title'] for x in listed if x['id'] == job.pk), 'Cedar.txt')


    def test_invalid_queued_filename_rejected_before_job(self):
        from artifacts.jobs import GenerationJob
        response = self.client.post('/api/artifacts/jobs/', {'prompt':'Create a Project Cedar report', 'provider':'ollama', 'format':'text', 'filename':'Cedar.pdf'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(GenerationJob.objects.filter(owner_sub='phase1611r-owner-a').exists())
