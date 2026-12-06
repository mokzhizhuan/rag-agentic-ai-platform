from unittest import TestCase

from .extraction_pipeline import (
    EXTRACTION_PIPELINE_PROFILE,
    process_extracted_claims,
)


class ExtractionPipelineTests(TestCase):

    def test_clean_claim(self):

        response = "The server stores records."

        result = process_extracted_claims(
            response, [response]
        )

        self.assertEqual(
            result.normalized_claims,
            (response,),
        )

        self.assertFalse(result.review_required)
        self.assertFalse(result.candidate_available)

    def test_metadata_removed(self):

        claim = "The motor consumes 500 watts."

        result = process_extracted_claims(
            claim + " [1]",
            [claim, "Reference [1] is cited."],
        )

        self.assertEqual(
            result.normalized_claims,
            (claim,),
        )

        self.assertEqual(
            len(result.normalization.removed_metadata),
            1,
        )

        self.assertFalse(result.review_required)

    def test_duplicate_removed(self):

        claim = "The server stores records."

        result = process_extracted_claims(
            claim,
            [claim, claim],
        )

        self.assertEqual(
            result.normalized_claims,
            (claim,),
        )

        self.assertEqual(
            len(result.normalization.removed_duplicates),
            1,
        )

    def test_missing_number_review(self):

        result = process_extracted_claims(
            "The archive stores three records.",
            ["The archive stores records."],
        )

        self.assertTrue(result.review_required)
        self.assertFalse(result.candidate_available)

        self.assertIn(
            ("potential_missing_number", "3"),
            {
                (issue.code, issue.value)
                for issue in result.integrity.issues
            },
        )

    def test_attribution_not_flagged(self):

        result = process_extracted_claims(
            "The server stores records, "
            "as stated in Section 8. [1]",
            ["The server stores records."],
        )

        self.assertFalse(result.review_required)

    def test_conditional_candidate_not_applied(self):

        response = (
            "The motor operates only when power is available."
        )

        claims = ["The motor operates."]

        result = process_extracted_claims(
            response, claims
        )

        self.assertTrue(result.candidate_available)

        self.assertEqual(
            result.normalized_claims,
            tuple(claims),
        )

        self.assertEqual(
            result.conditional.candidate_claims,
            (response,),
        )

        self.assertFalse(
            result.candidate_integrity.review_required
        )

        self.assertTrue(result.review_required)

    def test_complex_condition_manual_review(self):

        result = process_extracted_claims(
            "The motor operates only when power is available. "
            "The motor consumes 500 watts.",
            ["The motor operates."],
        )

        self.assertEqual(
            result.conditional.status,
            "manual_review",
        )

        self.assertTrue(result.review_required)
        self.assertFalse(result.candidate_available)

    def test_pure_refusal(self):

        result = process_extracted_claims(
            "I could not find enough information to answer that.",
            [],
        )

        self.assertEqual(result.normalized_claims, ())
        self.assertFalse(result.review_required)

    def test_inputs_preserved(self):

        claims = [
            "The motor consumes 500 watts.",
            "[1]",
        ]

        before = claims.copy()

        result = process_extracted_claims(
            "The motor consumes 500 watts. [1]",
            claims,
        )

        self.assertEqual(claims, before)
        self.assertEqual(result.raw_claims, tuple(before))

    def test_profile(self):

        result = process_extracted_claims(
            "Example.",
            [],
        )

        self.assertEqual(
            result.profile,
            EXTRACTION_PIPELINE_PROFILE,
        )
