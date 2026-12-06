"""Regression tests for bounded structural retry."""

import asyncio

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from . import reference_recall_retry as retry

from .guarded_metrics import EvaluationValidationError

from .reference_claim_recall import RecallValidationError


CLAIM = "Device A stores records."

EVIDENCE = "Device A stores records."


def result(value=1, statement=CLAIM):

    return [{
        "statement": statement,
        "verdict": value,
        "reason": "Synthetic explanation.",
    }]


class ReferenceRecallRetryTests(IsolatedAsyncioTestCase):

    async def invoke(self):

        return await retry.verify_reference_claim_with_retry(
            llm=None,
            claim=CLAIM,
            evidence=EVIDENCE,
        )

    async def test_success_no_retry(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = result()

            outcome = await self.invoke()

            verify.assert_awaited_once()

        self.assertEqual(outcome["verdict"], 1)
        self.assertEqual(outcome["attempt_count"], 1)
        self.assertFalse(outcome["recovered"])
        self.assertEqual(outcome["validation_failures"], [])

    async def test_zero_verdict_no_retry(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = result(0)

            outcome = await self.invoke()

            verify.assert_awaited_once()

        self.assertEqual(outcome["verdict"], 0)
        self.assertFalse(outcome["recovered"])

    async def test_validation_failure_recovers(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                EvaluationValidationError("Invalid output."),
                result(),
            ]

            outcome = await self.invoke()

            self.assertEqual(verify.await_count, 2)

        self.assertEqual(outcome["attempt_count"], 2)
        self.assertTrue(outcome["recovered"])

        self.assertEqual(
            outcome["validation_failures"],
            ["EvaluationValidationError"],
        )

    async def test_wrong_identity_recovers(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                result(statement="Wrong claim."),
                result(),
            ]

            outcome = await self.invoke()

        self.assertEqual(outcome["statement"], CLAIM)
        self.assertTrue(outcome["recovered"])

    async def test_recovery_can_return_zero(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                [],
                result(0),
            ]

            outcome = await self.invoke()

            self.assertEqual(verify.await_count, 2)

        self.assertEqual(outcome["verdict"], 0)
        self.assertTrue(outcome["recovered"])

    async def test_exhausted_retry_propagates(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                EvaluationValidationError("Failure one."),
                EvaluationValidationError("Failure two."),
            ]

            with self.assertRaises(
                EvaluationValidationError
            ):

                await self.invoke()

            self.assertEqual(verify.await_count, 2)

    async def test_repeated_invalid_verdict(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = result(2)

            with self.assertRaises(
                RecallValidationError
            ):

                await self.invoke()

            self.assertEqual(verify.await_count, 2)

    async def test_unexpected_error_not_retried(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = RuntimeError(
                "Unexpected runtime error."
            )

            with self.assertRaises(RuntimeError):

                await self.invoke()

            verify.assert_awaited_once()

    async def test_timeout_not_retried(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = asyncio.TimeoutError()

            with self.assertRaises(asyncio.TimeoutError):

                await self.invoke()

            verify.assert_awaited_once()

    async def test_cancellation_not_retried(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = asyncio.CancelledError()

            with self.assertRaises(asyncio.CancelledError):

                await self.invoke()

            verify.assert_awaited_once()

    async def test_invalid_claim_no_inference(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            with self.assertRaises(RecallValidationError):

                await retry.verify_reference_claim_with_retry(
                    llm=None,
                    claim=" ",
                    evidence=EVIDENCE,
                )

            verify.assert_not_awaited()

    async def test_retry_preserves_arguments(self):

        with patch.object(
            retry,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                [],
                result(),
            ]

            await self.invoke()

            first, second = verify.await_args_list

        self.assertEqual(first, second)

        self.assertEqual(
            first.kwargs["claims"],
            [CLAIM],
        )

        self.assertEqual(
            first.kwargs["evidence"],
            EVIDENCE,
        )

        self.assertTrue(
            first.kwargs["enforce_count"]
        )
