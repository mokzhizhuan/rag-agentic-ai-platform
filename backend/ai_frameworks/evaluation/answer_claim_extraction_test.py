"""Tests for experimental answer claim extraction."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from .answer_claim_extraction import (
    extract_answer_claims,
)

from .guarded_metrics import (
    EvaluationValidationError,
)


class AnswerExtractionTests(IsolatedAsyncioTestCase):

    async def invoke(self, response, claims):

        decomposer = SimpleNamespace(
            _decompose_claims=AsyncMock(
                return_value=claims
            )
        )

        result = await extract_answer_claims(
            decomposer=decomposer,
            response=response,
        )

        return result, decomposer


    async def test_clean_answer(self):

        text = "Device A stores records."

        result, decomposer = await self.invoke(
            text, [text]
        )

        self.assertEqual(
            result["status"],
            "candidate_ready",
        )

        self.assertEqual(
            result["answer_claims"], [text]
        )

        decomposer._decompose_claims.assert_awaited_once_with(
            text
        )


    async def test_mixed_refusal(self):

        fact = "Device A stores records."

        response = (
            "I cannot fully answer that. "
            + fact
        )

        result, decomposer = await self.invoke(
            response, [fact]
        )

        self.assertEqual(
            result["answer_claims"], [fact]
        )

        self.assertTrue(
            result["diagnostics"]["preprocessing"]["changed"]
        )

        decomposer._decompose_claims.assert_awaited_once_with(
            fact
        )


    async def test_pure_refusal(self):

        result, _ = await self.invoke(
            "I cannot fully answer that.",
            [],
        )

        self.assertEqual(
            result["status"], "no_claims"
        )

        self.assertEqual(
            result["claim_count"], 0
        )


    async def test_empty_response(self):

        result, decomposer = await self.invoke(
            " ", []
        )

        self.assertEqual(
            result["status"],
            "not_applicable",
        )

        self.assertEqual(
            result["logical_calls"], 0
        )

        decomposer._decompose_claims.assert_not_awaited()


    async def test_duplicate_removed(self):

        fact = "Device A stores records."

        result, _ = await self.invoke(
            fact,
            [fact, fact],
        )

        self.assertEqual(
            result["answer_claims"], [fact]
        )

        self.assertEqual(
            result["raw_claims"], [fact, fact]
        )


    async def test_metadata_removed(self):

        fact = "Device A stores records."

        result, _ = await self.invoke(
            fact + " [1]",
            [fact, "[1]"],
        )

        self.assertEqual(
            result["answer_claims"], [fact]
        )


    async def test_unsupported_claim_retained(self):

        text = "Device A supports teleportation."

        result, _ = await self.invoke(
            text, [text]
        )

        self.assertEqual(
            result["answer_claims"], [text]
        )


    async def test_negation_preserved(self):

        text = "Device A does not store passwords."

        result, _ = await self.invoke(
            text, [text]
        )

        self.assertEqual(
            result["answer_claims"], [text]
        )


    async def test_case_sensitive_identity(self):

        claims = [
            'The file is "Config.json".',
            'The file is "config.json".',
        ]

        result, _ = await self.invoke(
            " ".join(claims),
            claims,
        )

        self.assertEqual(
            result["answer_claims"], claims
        )


    async def test_missing_number_review(self):

        result, _ = await self.invoke(
            "The queue supports 500 jobs.",
            ["The queue supports jobs."],
        )

        self.assertTrue(
            result["review_required"]
        )

        self.assertEqual(
            result["status"],
            "review_required",
        )


    async def test_conditional_not_replaced(self):

        claims = [
            "The gateway accepts requests.",
            "The certificate is valid.",
        ]

        result, _ = await self.invoke(
            "The gateway accepts requests only if the certificate is valid.",
            claims,
        )

        self.assertTrue(
            result["review_required"]
        )

        self.assertEqual(
            result["answer_claims"], claims
        )


    async def test_invalid_container(self):

        with self.assertRaises(
            EvaluationValidationError
        ):

            await self.invoke(
                "Device A stores records.",
                "Device A stores records.",
            )


    async def test_invalid_claim(self):

        with self.assertRaises(
            EvaluationValidationError
        ):

            await self.invoke(
                "Device A stores records.",
                [None],
            )


    async def test_blank_claim(self):

        with self.assertRaises(
            EvaluationValidationError
        ):

            await self.invoke(
                "Device A stores records.",
                [" "],
            )


    async def test_invalid_response_type(self):

        with self.assertRaises(TypeError):

            await self.invoke(
                None, []
            )
