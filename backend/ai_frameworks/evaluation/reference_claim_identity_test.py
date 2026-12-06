"""Regression tests for reference claim identity."""

from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from types import SimpleNamespace

from .reference_claim_recall import (
    reference_claim_identity,
    validate_reference_claims,
    RecallValidationError,
)

from .reference_claim_extraction import (
    extract_reference_claims,
)


CLAIMS = (
    'The filesystem contains a file named "Config.json".',
    'The filesystem contains a file named "config.json".',
)


class ReferenceIdentityTests(TestCase):

    def test_quoted_case_sensitive_names(self):

        self.assertEqual(
            validate_reference_claims(CLAIMS),
            CLAIMS,
        )

    def test_backtick_identifiers(self):

        claims = (
            "The function is `getData`.",
            "The function is `getdata`.",
        )

        self.assertEqual(
            validate_reference_claims(claims),
            claims,
        )

    def test_ordinary_prose_duplicates(self):

        with self.assertRaises(RecallValidationError):

            validate_reference_claims([
                "Same fact.",
                "same fact.",
            ])

    def test_whitespace_duplicates(self):

        with self.assertRaises(RecallValidationError):

            validate_reference_claims([
                "Device stores data.",
                "Device   stores data.",
            ])

    def test_identical_quoted_literals(self):

        with self.assertRaises(RecallValidationError):

            validate_reference_claims([
                'The file is "Config.json".',
                'the file is "Config.json".',
            ])

    def test_quoted_whitespace_preserved(self):

        self.assertNotEqual(
            reference_claim_identity('The key is "A B".'),
            reference_claim_identity('The key is "A  B".'),
        )

    def test_quoted_negation_preserved(self):

        claims = (
            'The value is "Enabled".',
            'The value is not "Enabled".',
        )

        self.assertEqual(
            validate_reference_claims(claims),
            claims,
        )

    def test_invalid_claim_still_rejected(self):

        with self.assertRaises(RecallValidationError):

            validate_reference_claims([" "])


class ReferenceIdentityIntegrationTests(
    IsolatedAsyncioTestCase
):

    async def test_s08_extraction_pipeline(self):

        reference = (
            'The filesystem contains a file named '
            '"Config.json" and a file named "config.json".'
        )

        decomposer = SimpleNamespace(
            _decompose_claims=AsyncMock(
                return_value=list(CLAIMS)
            )
        )

        result = await extract_reference_claims(
            decomposer=decomposer,
            reference=reference,
            answerable=True,
        )

        self.assertEqual(
            result["reference_claims"],
            list(CLAIMS),
        )

        self.assertEqual(
            result["raw_claims"],
            list(CLAIMS),
        )

        decomposer._decompose_claims.assert_awaited_once_with(
            reference
        )

    async def test_unanswerable_still_skips_inference(self):

        decomposer = SimpleNamespace(
            _decompose_claims=AsyncMock()
        )

        result = await extract_reference_claims(
            decomposer=decomposer,
            reference="The maximum capacity is unspecified.",
            answerable=False,
        )

        self.assertEqual(
            result["status"],
            "not_applicable",
        )

        self.assertEqual(
            result["logical_calls"],
            0,
        )

        decomposer._decompose_claims.assert_not_awaited()
