"""No-inference orchestration regression tests."""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from . import application_evaluator_integrated as m


def extraction(status='candidate_ready'):
    claims = ['Device A stores records.'] if status == 'candidate_ready' else []
    return {'profile': m.ANSWER_EXTRACTION_PROFILE_V2, 'status': status,
            'answer_claims': claims, 'claim_count': len(claims),
            'review_required': False, 'logical_calls': 1, 'raw_claims': claims}


def outcome(profile, score=1.0, status='success', **extra):
    return {'profile': profile, 'score': score, 'status': status, **extra}


class OutcomeTests(TestCase):
    def test_valid_zero(self):
        m.validate_outcome({'status': 'success', 'score': 0}, 'faithfulness')

    def test_null_undefined(self):
        m.validate_outcome({'status': 'undefined', 'score': None}, 'faithfulness')

    def test_invalid_score(self):
        for value in (True, float('nan'), float('inf'), -0.1, 1.1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                m.validate_outcome({'status': 'success', 'score': value}, 'faithfulness')

    def test_failed_numeric_rejected(self):
        with self.assertRaises(ValueError):
            m.validate_outcome({'status': 'failed', 'score': 0}, 'faithfulness')

    def test_negative_relevancy_allowed(self):
        m.validate_outcome({'status': 'success', 'score': -0.2}, 'answer_relevancy')

    def test_pending_rejected(self):
        with self.assertRaises(ValueError):
            m.validate_outcome({'status': 'pending', 'score': None}, 'faithfulness')


class OrchestrationTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.record = {'case_id': 'R02-keycloak', 'engine': 'custom', 'response': 'Device A stores records.',
                       'reference': 'Device A stores records.', 'question': 'What does Device A do?',
                       'answerable': True, 'retrieved_contexts': ['Device A stores records.'],
                       'prompt_profile': 'original-v1', 'top_k': 2, 'threshold': 0.15,
                       'captured_at': '2026-12-05T00:00:00Z', 'context_sha256': ['test'], 'model': 'llama3.2'}
        self.manifest = {'manifest_sha256': 'test'}
        self.precision = SimpleNamespace(ascore=AsyncMock(return_value=SimpleNamespace(value=1.0)))
        self.relevancy = SimpleNamespace(ascore=AsyncMock(return_value=SimpleNamespace(value=0.8)))
        def mock(name, **kwargs):
            p = patch.object(m, name, **kwargs)
            self.addCleanup(p.stop)
            return p.start()
        mock('resolve_reviewed_claims', return_value=('Device A stores records.',))
        mock('validate_capture_scope', return_value={'retrieval_scope_profile': 'document-scoped-v1'})
        self.extract = mock('extract_answer_claims_v2', new_callable=AsyncMock, return_value=extraction())
        self.recall = mock('evaluate_reviewed_recall', new_callable=AsyncMock, return_value=outcome(m.INTEGRATED_RECALL_PROFILE))
        self.faith = mock('evaluate_answer_faithfulness', new_callable=AsyncMock, return_value=outcome(m.FAITHFULNESS_PROFILE))
        self.correct = mock('evaluate_reviewed_factual_correctness', new_callable=AsyncMock, return_value=outcome(m.FACTUAL_CORRECTNESS_PROFILE))

    async def run_record(self):
        audit, rows = await m.evaluate_record(self.record, self.manifest, judge=None, decomposer=None,
                                               precision_metric=self.precision, relevancy_metric=self.relevancy)
        self.assertEqual(len(rows), 5)
        self.assertEqual({r['metric'] for r in rows}, set(m.PROFILES))
        return audit, {r['metric']: r for r in rows}

    async def test_shared_extraction(self):
        audit, rows = await self.run_record()
        self.extract.assert_awaited_once()
        self.assertIs(self.faith.await_args.kwargs['extraction'], self.correct.await_args.kwargs['extraction'])
        self.assertIs(audit['extraction'], self.faith.await_args.kwargs['extraction'])
        self.assertTrue(all(r['status'] == 'success' for r in rows.values()))

    async def test_native_arguments(self):
        await self.run_record()
        self.precision.ascore.assert_awaited_once_with(user_input=self.record['question'], reference=self.record['reference'], retrieved_contexts=self.record['retrieved_contexts'])
        self.relevancy.ascore.assert_awaited_once_with(user_input=self.record['question'], response=self.record['response'])

    async def test_provenance(self):
        _, rows = await self.run_record()
        for name, row in rows.items():
            self.assertEqual(row['metric_profile'], m.PROFILES[name])
            self.assertEqual(row['response_sha256'], m.sha(self.record['response']))
            self.assertEqual(row['context_sha256'], self.record['context_sha256'])

    async def test_unanswerable_no_inference(self):
        self.record['answerable'] = False
        audit, rows = await self.run_record()
        self.assertEqual(audit['status'], 'not_applicable')
        self.assertTrue(all(r['status'] == 'not_applicable' for r in rows.values()))
        for call in (self.extract, self.recall, self.faith, self.correct, self.precision.ascore, self.relevancy.ascore):
            call.assert_not_awaited()

    async def test_extraction_failure_isolated(self):
        self.extract.side_effect = RuntimeError('bad extraction')
        audit, rows = await self.run_record()
        self.assertEqual(audit['status'], 'failed')
        for name in ('faithfulness', 'factual_correctness'):
            self.assertEqual(rows[name]['status'], 'failed')
            self.assertIsNone(rows[name]['score'])
        for name in ('context_precision', 'context_recall', 'answer_relevancy'):
            self.assertEqual(rows[name]['status'], 'success')
        self.faith.assert_not_awaited()
        self.correct.assert_not_awaited()

    async def test_metric_failure_isolated(self):
        self.faith.side_effect = RuntimeError('bad faithfulness')
        _, rows = await self.run_record()
        self.assertEqual(rows['faithfulness']['status'], 'failed')
        self.assertIsNone(rows['faithfulness']['total_attempts'])
        self.assertEqual(rows['factual_correctness']['status'], 'success')
        self.faith.assert_awaited_once()

    async def test_native_invalid_score(self):
        self.precision.ascore.return_value = SimpleNamespace(value=float('nan'))
        _, rows = await self.run_record()
        self.assertEqual(rows['context_precision']['status'], 'failed')
        self.assertIsNone(rows['context_precision']['score'])

    async def test_empty_evidence(self):
        self.record['retrieved_contexts'] = []
        self.recall.return_value = outcome(m.INTEGRATED_RECALL_PROFILE, 0)
        self.faith.return_value = outcome(m.FAITHFULNESS_PROFILE, None, 'not_applicable')
        _, rows = await self.run_record()
        self.precision.ascore.assert_not_awaited()
        self.assertEqual(rows['context_recall']['score'], 0)
        self.assertEqual(rows['context_recall']['score_origin'], 'deterministic-empty-retrieval')
        self.assertEqual(rows['faithfulness']['status'], 'not_applicable')

    async def test_empty_response(self):
        self.record['response'] = ''
        self.extract.return_value = extraction('not_applicable')
        self.faith.return_value = outcome(m.FAITHFULNESS_PROFILE, None, 'not_applicable')
        self.correct.return_value = outcome(m.FACTUAL_CORRECTNESS_PROFILE, None, 'not_applicable')
        _, rows = await self.run_record()
        self.relevancy.ascore.assert_not_awaited()
        self.assertEqual(rows['answer_relevancy']['status'], 'not_applicable')
        self.assertEqual(rows['context_recall']['status'], 'success')

    async def test_review_flags_preserved(self):
        self.faith.return_value = outcome(m.FAITHFULNESS_PROFILE, score_provisional=True, review_required=True)
        _, rows = await self.run_record()
        self.assertTrue(rows['faithfulness']['score_provisional'])
        self.assertTrue(rows['faithfulness']['review_required'])

    async def test_confirmed_refusal(self):
        self.record.update(case_id='R01-framework-comparison', engine='langgraph', response='I could not find enough information in your uploaded documents to answer that.')
        self.extract.return_value = extraction('no_claims')
        self.faith.return_value = outcome(m.FAITHFULNESS_PROFILE, None, 'undefined')
        self.correct.return_value = outcome(m.FACTUAL_CORRECTNESS_PROFILE, 0, confirmed_refusal=True)
        _, rows = await self.run_record()
        self.assertTrue(self.correct.await_args.kwargs['confirmed_refusal'])
        self.assertEqual(rows['factual_correctness']['score_origin'], 'deterministic-confirmed-refusal')

    async def test_unreviewed_empty_not_refusal(self):
        self.extract.return_value = extraction('no_claims')
        self.correct.return_value = outcome(m.FACTUAL_CORRECTNESS_PROFILE, None, 'undefined')
        _, rows = await self.run_record()
        self.assertFalse(self.correct.await_args.kwargs['confirmed_refusal'])
        self.assertEqual(rows['factual_correctness']['status'], 'undefined')

    async def test_wrong_metric_profile(self):
        self.recall.return_value = outcome('unexpected')
        _, rows = await self.run_record()
        self.assertEqual(rows['context_recall']['status'], 'failed')
