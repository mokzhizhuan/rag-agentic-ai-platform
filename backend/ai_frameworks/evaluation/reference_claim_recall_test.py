"""Regression tests for fixed-denominator reference recall."""

from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from . import reference_claim_recall as recall


CLAIMS = (
    "Device A stores records.",
    "Device A encrypts records.",
)

CONTEXTS = [
    "Device A stores records."
]


def verdict(claim, value):

    return [{
        "statement": claim,
        "verdict": value,
        "reason": "Synthetic verification result.",
    }]


class ReferenceValidationTests(TestCase):

    def test_valid_claims(self):

        self.assertEqual(
            recall.validate_reference_claims(CLAIMS),
            CLAIMS,
        )

    def test_empty_claims_rejected(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_reference_claims([])

    def test_blank_claim_rejected(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_reference_claims([" "])

    def test_duplicate_claim_rejected(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_reference_claims([
                "Same fact.",
                "same   fact.",
            ])

    def test_invalid_claim_type(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_reference_claims([123])

    def test_claim_limit(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_reference_claims([
                str(i) for i in range(33)
            ])

    def test_invalid_context_container(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_contexts("Not a list.")

    def test_blank_context_rejected(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_contexts([" "])

    def test_invalid_context_type(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_contexts([123])

    def test_wrong_claim_identity(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_single_verdict(
                CLAIMS[0],
                verdict("Different statement.", 1),
            )

    def test_missing_verdict(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_single_verdict(
                CLAIMS[0], []
            )

    def test_extra_verdict(self):

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_single_verdict(
                CLAIMS[0],
                verdict(CLAIMS[0], 1)
                + verdict(CLAIMS[1], 0),
            )

    def test_invalid_binary_value(self):

        for value in (-1, 2, True, 1.0, "1"):

            with self.subTest(value=value):

                with self.assertRaises(
                    recall.RecallValidationError
                ):

                    recall.validate_single_verdict(
                        CLAIMS[0],
                        verdict(CLAIMS[0], value),
                    )

    def test_empty_reason(self):

        result = verdict(CLAIMS[0], 1)
        result[0]["reason"] = " "

        with self.assertRaises(recall.RecallValidationError):

            recall.validate_single_verdict(
                CLAIMS[0], result
            )


class ReferenceRecallAsyncTests(IsolatedAsyncioTestCase):

    async def test_fully_supported(self):

        with patch.object(
            recall,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1),
                verdict(CLAIMS[1], 1),
            ]

            result = await recall.evaluate_reference_claims(
                llm=None,
                claims=CLAIMS,
                retrieved_contexts=CONTEXTS,
            )

        self.assertEqual(result["score"], 1.0)
        self.assertEqual(result["reference_claim_count"], 2)
        self.assertEqual(result["logical_calls"], 2)

    async def test_partial_support(self):

        with patch.object(
            recall,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1),
                verdict(CLAIMS[1], 0),
            ]

            result = await recall.evaluate_reference_claims(
                llm=None,
                claims=CLAIMS,
                retrieved_contexts=CONTEXTS,
            )

        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["supported_claims"], 1)
        self.assertEqual(result["reference_claim_count"], 2)

    async def test_all_unsupported(self):

        with patch.object(
            recall,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 0),
                verdict(CLAIMS[1], 0),
            ]

            result = await recall.evaluate_reference_claims(
                llm=None,
                claims=CLAIMS,
                retrieved_contexts=CONTEXTS,
            )

        self.assertEqual(result["score"], 0.0)

    async def test_empty_context_no_inference(self):

        with patch.object(
            recall,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            result = await recall.evaluate_reference_claims(
                llm=None,
                claims=CLAIMS,
                retrieved_contexts=[],
            )

            verify.assert_not_awaited()

        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["logical_calls"], 0)
        self.assertEqual(result["reference_claim_count"], 2)

    async def test_failed_claim_no_partial_score(self):

        with patch.object(
            recall,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1),
                recall.RecallValidationError(
                    "Synthetic structural failure."
                ),
            ]

            with self.assertRaises(
                recall.RecallValidationError
            ):

                await recall.evaluate_reference_claims(
                    llm=None,
                    claims=CLAIMS,
                    retrieved_contexts=CONTEXTS,
                )

    async def test_single_claim_requests(self):

        with patch.object(
            recall,
            "verify_claims_by_id",
            new_callable=AsyncMock,
        ) as verify:

            verify.side_effect = [
                verdict(CLAIMS[0], 1),
                verdict(CLAIMS[1], 0),
            ]

            result = await recall.evaluate_reference_claims(
                llm=None,
                claims=CLAIMS,
                retrieved_contexts=CONTEXTS,
            )

        self.assertEqual(verify.await_count, 2)

        for call, claim in zip(
            verify.await_args_list, CLAIMS
        ):

            self.assertEqual(
                call.kwargs["claims"], [claim]
            )

            self.assertTrue(
                call.kwargs["enforce_count"]
            )

            self.assertEqual(
                call.kwargs["evidence"],
                "\n".join(CONTEXTS),
            )

        self.assertEqual(
            [
                item["claim_id"]
                for item in result["classifications"]
            ],
            ["C001", "C002"],
        )
