"""Regression tests for bidirectional factual correctness."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from . import answer_factual_correctness as metric

REFERENCES = ['Device A stores records.', 'Device A encrypts records.']
ANSWERS = ['Device A stores records.', 'Device A supports teleportation.']


def extraction(claims=None, status='candidate_ready', review=False):
    claims = list(ANSWERS if claims is None else claims)
    return {'profile': 'test-extraction', 'status': status,
            'answer_claims': claims, 'claim_count': len(claims),
            'review_required': review}


def direction(claims, verdicts):
    return {'reference_claim_count': len(claims),
            'supported_claims': sum(verdicts),
            'score': sum(verdicts) / len(claims),
            'logical_calls': len(claims), 'total_attempts': len(claims),
            'recovered_claims': 0, 'validation_failure_count': 0,
            'classifications': [{'statement': c, 'verdict': v}
                                for c, v in zip(claims, verdicts)]}


class FactualCorrectnessTests(IsolatedAsyncioTestCase):
    async def invoke(self, **kwargs):
        settings = dict(llm=None, extraction=extraction(),
                        reference_claims=REFERENCES, answerable=True)
        settings.update(kwargs)
        return await metric.evaluate_factual_correctness(**settings)

    def test_f1_full(self):
        self.assertEqual(metric.calculate_f1(1.0, 1.0), 1.0)

    def test_f1_partial(self):
        self.assertAlmostEqual(metric.calculate_f1(1.0, 0.5), 2 / 3)

    def test_f1_zero(self):
        self.assertEqual(metric.calculate_f1(0.0, 0.0), 0.0)

    def test_invalid_f1_inputs(self):
        for value in (-0.1, 1.1, True, float('nan')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                metric.calculate_f1(value, 0.5)

    async def test_perfect_answer(self):
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [direction(REFERENCES, [1, 1]), direction(REFERENCES, [1, 1])]
            result = await self.invoke(extraction=extraction(REFERENCES))
        self.assertEqual(result['score'], 1.0)
        self.assertEqual(result['logical_calls'], 4)

    async def test_bidirectional_inputs(self):
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [direction(ANSWERS, [1, 0]), direction(REFERENCES, [1, 0])]
            result = await self.invoke()
            calls = verify.await_args_list
        self.assertEqual(result['score'], 0.5)
        self.assertEqual(calls[0].kwargs['claims'], ANSWERS)
        self.assertEqual(calls[0].kwargs['retrieved_contexts'], REFERENCES)
        self.assertEqual(calls[1].kwargs['claims'], REFERENCES)
        self.assertEqual(calls[1].kwargs['retrieved_contexts'], ANSWERS)

    async def test_correct_but_incomplete(self):
        claims = [REFERENCES[0]]
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [direction(claims, [1]), direction(REFERENCES, [1, 0])]
            result = await self.invoke(extraction=extraction(claims))
        self.assertEqual(result['precision'], 1.0)
        self.assertEqual(result['recall'], 0.5)
        self.assertAlmostEqual(result['score'], 2 / 3)

    async def test_additional_unsupported_fact(self):
        claims = REFERENCES + [ANSWERS[1]]
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [direction(claims, [1, 1, 0]), direction(REFERENCES, [1, 1])]
            result = await self.invoke(extraction=extraction(claims))
        self.assertAlmostEqual(result['precision'], 2 / 3)
        self.assertEqual(result['recall'], 1.0)
        self.assertAlmostEqual(result['score'], 0.8)

    async def test_all_incorrect(self):
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [direction(ANSWERS, [0, 0]), direction(REFERENCES, [0, 0])]
            result = await self.invoke()
        self.assertEqual(result['score'], 0.0)

    async def test_confirmed_refusal(self):
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            result = await self.invoke(extraction=extraction([], 'no_claims'), confirmed_refusal=True)
            verify.assert_not_awaited()
        self.assertEqual(result['score'], 0.0)
        self.assertEqual(result['logical_calls'], 0)

    async def test_unreviewed_empty_extraction(self):
        result = await self.invoke(extraction=extraction([], 'no_claims'))
        self.assertEqual(result['status'], 'undefined')
        self.assertIsNone(result['score'])
        self.assertTrue(result['review_required'])

    async def test_empty_response(self):
        result = await self.invoke(extraction=extraction([], 'not_applicable'))
        self.assertEqual(result['status'], 'not_applicable')
        self.assertIsNone(result['score'])

    async def test_unanswerable_reference(self):
        result = await self.invoke(answerable=False, reference_claims=[])
        self.assertEqual(result['status'], 'not_applicable')
        self.assertIsNone(result['score'])

    async def test_invalid_reference_denominator(self):
        with self.assertRaises(ValueError):
            await self.invoke(reference_claims=[])

    async def test_invalid_extraction(self):
        invalid = extraction()
        invalid['claim_count'] = 99
        with self.assertRaises(ValueError):
            await self.invoke(extraction=invalid)

    async def test_invalid_refusal(self):
        with self.assertRaises(ValueError):
            await self.invoke(confirmed_refusal=True)

    async def test_provisional_score(self):
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [direction(ANSWERS, [1, 0]), direction(REFERENCES, [1, 0])]
            result = await self.invoke(extraction=extraction(status='review_required', review=True))
        self.assertTrue(result['score_provisional'])

    async def test_failed_second_direction(self):
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [direction(ANSWERS, [1, 0]), RuntimeError('Verification failed.')]
            with self.assertRaises(RuntimeError):
                await self.invoke()

    async def test_verdict_identity_mismatch(self):
        invalid = direction(ANSWERS, [1, 0])
        invalid['classifications'][0]['statement'] = 'Different claim.'
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [invalid, direction(REFERENCES, [1, 0])]
            with self.assertRaises(ValueError):
                await self.invoke()

    async def test_directional_score_mismatch(self):
        invalid = direction(ANSWERS, [1, 0])
        invalid['score'] = 1.0
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [invalid, direction(REFERENCES, [1, 0])]
            with self.assertRaises(ValueError):
                await self.invoke()

    async def test_retry_metadata_aggregation(self):
        first = direction(ANSWERS, [1, 0])
        second = direction(REFERENCES, [1, 0])
        first.update(total_attempts=3, recovered_claims=1, validation_failure_count=1)
        with patch.object(metric, 'evaluate_claims_with_retry', new_callable=AsyncMock) as verify:
            verify.side_effect = [first, second]
            result = await self.invoke()
        self.assertEqual(result['logical_calls'], 4)
        self.assertEqual(result['total_attempts'], 5)
        self.assertEqual(result['recovered_claims'], 1)
        self.assertEqual(result['validation_failure_count'], 1)
