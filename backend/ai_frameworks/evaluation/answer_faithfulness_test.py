"""Regression tests for experimental answer faithfulness."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from . import answer_faithfulness as metric

from .reference_claim_recall import (
    RecallValidationError,
)


CLAIMS = [
    "Device A stores records.",
    "Device A encrypts records.",
]


def extraction(
    claims=None,
    status="candidate_ready",
    review=False,
):

    claims = list(CLAIMS if claims is None else claims)

    return {
        "profile": "test-extraction",
        "status": status,
        "answer_claims": claims,
        "claim_count": len(claims),
        "review_required": review,
    }


def verification(verdicts):

    return {
        "reference_claim_count": len(verdicts),
        "supported_claims": sum(verdicts),
        "logical_calls": len(verdicts),
        "total_attempts": len(verdicts),
        "recovered_claims": 0,
        "validation_failure_count": 0,
        "classifications": [
            {
                "statement": claim,
                "verdict": verdict,
                "claim_id": f"C{index:03d}",
            }
            for index, (claim, verdict) in enumerate(
                zip(CLAIMS, verdicts),
                start=1,
            )
        ],
    }


class AnswerFaithfulnessTests(IsolatedAsyncioTestCase):

    async def invoke(
        self,
        extracted=None,
        contexts=None,
        answerable=True,
    ):

        if extracted is None:
            extracted = extraction()

        if contexts is None:
            contexts = ["Device A stores records."]

        return await metric.evaluate_answer_faithfulness(
            llm=None,
            extraction=extracted,
            retrieved_contexts=contexts,
            answerable=answerable,
        )

    async def test_full_support(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = verification([1, 1])

            result = await self.invoke()

        self.assertEqual(result["score"], 1.0)
        self.assertEqual(result["supported_claims"], 2)

    async def test_partial_support(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = verification([1, 0])

            result = await self.invoke()

        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["unsupported_claims"], 1)

    async def test_zero_support(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = verification([0, 0])

            result = await self.invoke()

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["status"], "success")

    async def test_review_score_is_provisional(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = verification([1, 1])

            result = await self.invoke(
                extraction(
                    status="review_required",
                    review=True,
                )
            )

        self.assertTrue(result["review_required"])
        self.assertTrue(result["score_provisional"])

    async def test_empty_claims_undefined(self):

        result = await self.invoke(
            extraction([], "no_claims")
        )

        self.assertIsNone(result["score"])
        self.assertEqual(result["status"], "undefined")
        self.assertEqual(result["logical_calls"], 0)

    async def test_empty_response(self):

        result = await self.invoke(
            extraction([], "not_applicable")
        )

        self.assertIsNone(result["score"])
        self.assertEqual(result["status"], "not_applicable")

    async def test_empty_evidence(self):

        result = await self.invoke(contexts=[])

        self.assertIsNone(result["score"])
        self.assertEqual(result["status"], "not_applicable")
        self.assertEqual(result["logical_calls"], 0)

    async def test_unanswerable(self):

        result = await self.invoke(answerable=False)

        self.assertIsNone(result["score"])
        self.assertEqual(result["status"], "not_applicable")
        self.assertEqual(result["logical_calls"], 0)

    async def test_extraction_failure_rejected(self):

        with self.assertRaises(ValueError):

            await self.invoke(
                extraction(status="failed")
            )

    async def test_claim_count_mismatch(self):

        extracted = extraction()
        extracted["claim_count"] = 3

        with self.assertRaises(ValueError):

            await self.invoke(extracted)

    async def test_identity_mismatch(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            result = verification([1, 1])

            result["classifications"][0][
                "statement"
            ] = "Different claim."

            verify.return_value = result

            with self.assertRaises(ValueError):

                await self.invoke()

    async def test_retry_exhaustion_propagates(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = RecallValidationError(
                "Structural retry exhausted."
            )

            with self.assertRaises(RecallValidationError):

                await self.invoke()

    async def test_retry_metadata_preserved(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            recovered = verification([1, 0])

            recovered["total_attempts"] = 3
            recovered["recovered_claims"] = 1
            recovered["validation_failure_count"] = 1

            verify.return_value = recovered

            result = await self.invoke()

        self.assertEqual(result["logical_calls"], 2)
        self.assertEqual(result["total_attempts"], 3)
        self.assertEqual(result["recovered_claims"], 1)

    async def test_no_inference_for_no_claims(self):

        with patch.object(
            metric,
            "evaluate_claims_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            await self.invoke(
                extraction([], "no_claims")
            )

            verify.assert_not_awaited()
