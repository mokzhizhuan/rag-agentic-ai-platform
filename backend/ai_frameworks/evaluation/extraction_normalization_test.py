from unittest import TestCase

from .extraction_normalization import (
    NORMALIZATION_PROFILE,
    is_metadata_only,
    normalize_extracted_claims,
)


class ExtractionNormalizationTests(TestCase):

    def assert_preserved(self, claim):

        result = normalize_extracted_claims([claim])

        self.assertEqual(result.claims, (claim,))
        self.assertFalse(result.changed)

    def test_single_citation(self):

        self.assertTrue(is_metadata_only("[3]"))

    def test_multiple_citations(self):

        self.assertTrue(is_metadata_only("[1], [3]"))

    def test_reference_metadata(self):

        self.assertTrue(
            is_metadata_only("Reference [1] is cited.")
        )

    def test_citation_metadata(self):

        self.assertTrue(
            is_metadata_only("Citation [2] is cited.")
        )

    def test_filename_metadata(self):

        self.assertTrue(
            is_metadata_only("Document: manual.txt")
        )

    def test_pdf_metadata(self):

        self.assertTrue(
            is_metadata_only("Document: safety-report.pdf")
        )

    def test_meaningful_reference(self):

        self.assert_preserved(
            "Reference [3] describes the shutdown procedure."
        )

    def test_meaningful_document(self):

        self.assert_preserved(
            "Document: manual.txt contains safety procedures."
        )

    def test_array_index(self):

        self.assert_preserved(
            "The array element at index [3] contains 42."
        )

    def test_numeric_list(self):

        self.assert_preserved(
            "The array contains the values [1], [3]."
        )

    def test_negative_number(self):

        self.assert_preserved(
            "The temperature is -15 degrees Celsius."
        )

    def test_negation(self):

        self.assert_preserved(
            "The server does not encrypt stored files."
        )

    def test_uncertainty(self):

        self.assert_preserved(
            "The server may support 200 connections."
        )

    def test_condition(self):

        self.assert_preserved(
            "The pump operates at 25 degrees Celsius "
            "only when the valve is open."
        )

    def test_number_word(self):

        self.assert_preserved(
            "Section 5 contains three inspection procedures."
        )

    def test_model_identity(self):

        self.assert_preserved(
            "The system generates local embeddings using Model X."
        )

    def test_protection_qualifier(self):

        self.assert_preserved(
            "The gateway protects records from public exposure."
        )

    def test_exact_duplicate(self):

        claim = "The server stores records."

        result = normalize_extracted_claims(
            [claim, claim]
        )

        self.assertEqual(result.claims, (claim,))

        self.assertEqual(
            result.removed_duplicates,
            (claim,),
        )

    def test_whitespace_duplicate(self):

        claim = "The server stores records."

        result = normalize_extracted_claims(
            [claim, " " + claim + " "]
        )

        self.assertEqual(result.claims, (claim,))

        self.assertEqual(
            len(result.removed_duplicates),
            1,
        )

    def test_case_sensitive_identifiers(self):

        claims = [
            "The system uses Model X.",
            "The system uses Model x.",
        ]

        result = normalize_extracted_claims(claims)

        self.assertEqual(
            result.claims,
            tuple(claims),
        )

    def test_contradictory_claims_preserved(self):

        claims = [
            "The server encrypts stored files.",
            "The server does not encrypt stored files.",
        ]

        result = normalize_extracted_claims(claims)

        self.assertEqual(
            result.claims,
            tuple(claims),
        )

    def test_metadata_and_order(self):

        claims = [
            "The server stores records.",
            "[1]",
            "The server encrypts files.",
            "Reference [2] is cited.",
        ]

        result = normalize_extracted_claims(claims)

        self.assertEqual(
            result.claims,
            (claims[0], claims[2]),
        )

        self.assertEqual(
            result.removed_metadata,
            (claims[1], claims[3]),
        )

    def test_empty_list(self):

        result = normalize_extracted_claims([])

        self.assertEqual(result.claims, ())
        self.assertFalse(result.changed)

    def test_invalid_container(self):

        with self.assertRaises(TypeError):

            normalize_extracted_claims("A claim.")

    def test_invalid_claim(self):

        with self.assertRaises(TypeError):

            normalize_extracted_claims([None])

    def test_empty_claim(self):

        with self.assertRaises(ValueError):

            normalize_extracted_claims(["  "])

    def test_original_input_unchanged(self):

        claims = ["A factual claim.", "[1]"]

        original = claims.copy()

        normalize_extracted_claims(claims)

        self.assertEqual(claims, original)

    def test_idempotent_normalization(self):

        first = normalize_extracted_claims(
            ["A factual claim.", "[1]", "A factual claim."]
        )

        second = normalize_extracted_claims(
            first.claims
        )

        self.assertEqual(first.claims, second.claims)
        self.assertFalse(second.changed)

    def test_profile(self):

        result = normalize_extracted_claims([])

        self.assertEqual(
            result.profile,
            NORMALIZATION_PROFILE,
        )
