"""Integration tests for reviewed recall and bounded retry."""

import asyncio

from copy import deepcopy
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from . import reference_recall_integrated as integrated

from .reference_claim_recall import RecallValidationError

from .reference_recall_retry import RETRY_PROFILE


CLAIMS = (
    "Device A stores records.",
    "Device A encrypts records.",
)

CONTEXTS = [
    "Device A stores records."
]


def verdict(claim, value, attempts=1):

    return {
        "statement": claim,
        "verdict": value,
        "reason": "Synthetic verification.",
        "retry_profile": RETRY_PROFILE,
        "attempt_count": attempts,
        "validation_failures": (
            ["RecallValidationError"]
            if attempts == 2
            else []
        ),
        "recovered": attempts == 2,
    }


def fixture_manifest():

    payload = {
        "profile": integrated.MANIFEST_PROFILE,
        "cases": [
            {
                "case_id": "TEST",
                "reference": CLAIMS[0],
                "answerable": True,
                "reference_claims": [
                    {
                        "claim_id": "C001",
                        "statement": CLAIMS[0],
                    },
                ],
            },
            {
                "case_id": "TEST-NA",
                "reference": "Capacity is unspecified.",
                "answerable": False,
                "reference_claims": [],
            },
        ],
    }

    return {
        **payload,
        "manifest_sha256": integrated.fingerprint(
            payload
        ),
    }


class IntegratedRecallTests(IsolatedAsyncioTestCase):

    async def invoke(self, contexts=CONTEXTS):

        return await integrated.evaluate_claims_with_retry(
            llm=None,
            claims=CLAIMS,
            retrieved_contexts=contexts,
        )

    async def test_full_support(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1),
                verdict(CLAIMS[1], 1),
            ]

            result = await self.invoke()

        self.assertEqual(result["score"], 1.0)
        self.assertEqual(result["total_attempts"], 2)
        self.assertEqual(result["logical_calls"], 2)
        self.assertEqual(result["reference_claim_count"], 2)

    async def test_partial_support(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1),
                verdict(CLAIMS[1], 0),
            ]

            result = await self.invoke()

        self.assertEqual(result["score"], 0.5)

    async def test_zero_verdict_accepted(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 0),
                verdict(CLAIMS[1], 0),
            ]

            result = await self.invoke()

            self.assertEqual(verify.await_count, 2)

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["recovered_claims"], 0)

    async def test_recovery_metadata(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1, 2),
                verdict(CLAIMS[1], 0),
            ]

            result = await self.invoke()

        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["logical_calls"], 2)
        self.assertEqual(result["total_attempts"], 3)
        self.assertEqual(result["recovered_claims"], 1)
        self.assertEqual(result["validation_failure_count"], 1)

    async def test_recovered_zero(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 0, 2),
                verdict(CLAIMS[1], 1),
            ]

            result = await self.invoke()

        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["recovered_claims"], 1)

    async def test_empty_context(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            result = await self.invoke([])

            verify.assert_not_awaited()

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["logical_calls"], 0)
        self.assertEqual(result["total_attempts"], 0)
        self.assertEqual(result["reference_claim_count"], 2)

    async def test_exhaustion_no_partial_score(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1),
                RecallValidationError("Exhausted."),
            ]

            with self.assertRaises(RecallValidationError):
                await self.invoke()

    async def test_timeout_propagation(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = asyncio.TimeoutError()

            with self.assertRaises(asyncio.TimeoutError):
                await self.invoke()

    async def test_identity_rejection(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            verify.return_value = verdict(
                "Different statement.",
                1,
            )

            with self.assertRaises(RecallValidationError):
                await self.invoke()

    async def test_invalid_attempt_metadata(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            invalid = verdict(CLAIMS[0], 1)

            invalid["attempt_count"] = 3

            verify.return_value = invalid

            with self.assertRaises(RecallValidationError):
                await self.invoke()

    async def test_invalid_recovery_metadata(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            invalid = verdict(CLAIMS[0], 1)

            invalid["recovered"] = True

            verify.return_value = invalid

            with self.assertRaises(RecallValidationError):
                await self.invoke()

    async def test_invalid_retry_profile(self):

        with patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            invalid = verdict(CLAIMS[0], 1)

            invalid["retry_profile"] = "unknown"

            verify.return_value = invalid

            with self.assertRaises(RecallValidationError):
                await self.invoke()


class ReviewedManifestIntegrationTests(
    IsolatedAsyncioTestCase
):

    async def test_reviewed_claim_resolution(self):

        manifest = fixture_manifest()

        record = {
            "case_id": "TEST",
            "reference": CLAIMS[0],
            "answerable": True,
            "retrieved_contexts": [],
        }

        with patch.object(
            integrated,
            "APPROVED_MANIFEST_SHA256",
            manifest["manifest_sha256"],
        ):

            result = await integrated.evaluate_reviewed_recall(
                llm=None,
                manifest=manifest,
                record=record,
            )

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["reference_claim_count"], 1)
        self.assertEqual(result["logical_calls"], 0)

    async def test_unanswerable(self):

        manifest = fixture_manifest()

        record = {
            "case_id": "TEST-NA",
            "reference": "Capacity is unspecified.",
            "answerable": False,
        }

        with patch.object(
            integrated,
            "APPROVED_MANIFEST_SHA256",
            manifest["manifest_sha256"],
        ), patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            result = await integrated.evaluate_reviewed_recall(
                llm=None,
                manifest=manifest,
                record=record,
            )

            verify.assert_not_awaited()

        self.assertIsNone(result["score"])
        self.assertEqual(result["status"], "not_applicable")
        self.assertEqual(result["total_attempts"], 0)

    async def test_reference_mismatch(self):

        manifest = fixture_manifest()

        record = {
            "case_id": "TEST",
            "reference": "Changed reference.",
            "answerable": True,
            "retrieved_contexts": CONTEXTS,
        }

        with patch.object(
            integrated,
            "APPROVED_MANIFEST_SHA256",
            manifest["manifest_sha256"],
        ), patch.object(
            integrated,
            "verify_reference_claim_with_retry",
            new_callable=AsyncMock,
        ) as verify:

            with self.assertRaises(ValueError):

                await integrated.evaluate_reviewed_recall(
                    llm=None,
                    manifest=manifest,
                    record=record,
                )

            verify.assert_not_awaited()

    async def test_recomputed_manifest_tamper(self):

        manifest = fixture_manifest()

        altered = deepcopy(manifest)

        altered["cases"][0]["reference_claims"][0][
            "statement"
        ] = "Invented claim."

        payload = {
            key: value
            for key, value in altered.items()
            if key != "manifest_sha256"
        }

        altered["manifest_sha256"] = integrated.fingerprint(
            payload
        )

        with patch.object(
            integrated,
            "APPROVED_MANIFEST_SHA256",
            manifest["manifest_sha256"],
        ):

            with self.assertRaises(ValueError):

                integrated.validate_manifest_identity(
                    altered
                )
