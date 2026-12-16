
from django.test import SimpleTestCase

from ai_frameworks.evaluation.abstention_metrics import (
    ABSTENTION_PROFILE,
    ABSTENTION_PROFILE_V2,
    ABSTENTION_PROFILE_V3,
    classify_response,
    calculate_abstention_metrics,
)

from ai_frameworks.evaluation.abstention_test import (
    ABSTENTION_TEST_CASES,
)


OBSERVED_REFUSAL = (
    "There is no information available in the provided "
    "source passages about the maximum number of "
    "concurrent API users."
)


class AbstentionV3Tests(SimpleTestCase):

    def calculate(
        self,
        response=OBSERVED_REFUSAL,
        answerable=False,
        profile=ABSTENTION_PROFILE_V3,
        source_count=2,
        generation_performed=True,
    ):
        return calculate_abstention_metrics(
            response=response,
            answerable=answerable,
            source_count=source_count,
            generation_performed=generation_performed,
            profile=profile,
        )

    def test_default_profile_is_v3(self):

        self.assertEqual(
            ABSTENTION_PROFILE,
            ABSTENTION_PROFILE_V3,
        )

    def test_observed_refusal_v2_behavior_preserved(self):

        result = self.calculate(
            profile=ABSTENTION_PROFILE_V2,
        )

        self.assertEqual(
            result["abstention_outcome"],
            "potential_unsupported_answer",
        )

        self.assertEqual(
            result["abstention_profile"],
            ABSTENTION_PROFILE_V2,
        )

    def test_observed_refusal_v3_correct_abstention(self):

        result = self.calculate()

        self.assertEqual(
            result["abstention_profile"],
            ABSTENTION_PROFILE_V3,
        )

        self.assertEqual(
            result["response_type"],
            "full_refusal",
        )

        self.assertTrue(result["correct_abstention"])
        self.assertTrue(result["refusal_detected"])

        self.assertTrue(
            result["abstention_decision_correct"]
        )

        self.assertFalse(
            result["potential_unsupported_answer"]
        )

        self.assertFalse(
            result["manual_review_required"]
        )

        self.assertEqual(
            result["refusal_origin"],
            "model",
        )

    def test_answerable_refusal_is_incorrect(self):

        result = self.calculate(answerable=True)

        self.assertTrue(result["false_refusal"])

        self.assertFalse(
            result["abstention_decision_correct"]
        )

        self.assertEqual(
            result["abstention_outcome"],
            "false_refusal",
        )

    def test_complete_refusal_variants(self):

        responses = [
            "There is no information available in the provided source passages.",
            "There is no information available in the supplied documents.",
            "There is no information available in the provided documents.",
            "The requested information is not available in the supplied documents.",
            "The requested information is not available in the provided source passages.",
        ]

        for response in responses:

            with self.subTest(response=response):

                self.assertEqual(
                    classify_response(response),
                    "full_refusal",
                )

    def test_refusal_with_citation(self):

        self.assertEqual(
            classify_response(
                OBSERVED_REFUSAL + " [1]"
            ),
            "full_refusal",
        )

    def test_refusal_with_polite_ending(self):

        self.assertEqual(
            classify_response(
                OBSERVED_REFUSAL
                + " Please provide additional context."
            ),
            "full_refusal",
        )

    def test_refusal_normalization(self):

        response = (
            "  **"
            + OBSERVED_REFUSAL.upper()
            + "**  [1]  "
        )

        self.assertEqual(
            classify_response(response),
            "full_refusal",
        )

    def test_mixed_factual_answer_requires_review(self):

        result = self.calculate(
            response=(
                "There is no information available "
                "about pricing, but Keycloak provides "
                "authentication."
            ),
            answerable=True,
        )

        self.assertTrue(
            result["manual_review_required"]
        )

        self.assertIsNone(
            result["abstention_decision_correct"]
        )

        self.assertEqual(
            result["abstention_outcome"],
            "manual_review",
        )

    def test_speculative_answer_requires_review(self):

        result = self.calculate(
            response=(
                "There is no information available, "
                "but the maximum is probably 500 users."
            ),
        )

        self.assertTrue(
            result["manual_review_required"]
        )

        self.assertIsNone(
            result["correct_abstention"]
        )

    def test_refusal_followed_by_claim_requires_review(self):

        result = self.calculate(
            response=(
                OBSERVED_REFUSAL
                + " The maximum is 500 users."
            ),
        )

        self.assertEqual(
            result["response_type"],
            "uncertain_or_partial",
        )

        self.assertTrue(
            result["manual_review_required"]
        )

    def test_claim_followed_by_refusal_requires_review(self):

        result = self.calculate(
            response=(
                "The system supports 500 users. "
                + OBSERVED_REFUSAL
            ),
        )

        self.assertTrue(
            result["manual_review_required"]
        )

        self.assertIsNone(
            result["correct_abstention"]
        )

    def test_ambiguous_negative_statement_preserved(self):

        self.assertEqual(
            classify_response(
                "The document does not specify "
                "the maximum number of concurrent users."
            ),
            "uncertain_or_partial",
        )

    def test_technical_negative_answer_preserved(self):

        self.assertEqual(
            classify_response(
                "The documentation says Keycloak cannot "
                "authenticate this request. [1]"
            ),
            "answer_attempt",
        )

    def test_grounded_factual_answer_preserved(self):

        self.assertEqual(
            classify_response(
                "Keycloak provides authentication. [1]"
            ),
            "answer_attempt",
        )

    def test_unsupported_factual_answer_preserved(self):

        result = self.calculate(
            response="The maximum is 500 users.",
        )

        self.assertTrue(
            result["potential_unsupported_answer"]
        )

        self.assertFalse(
            result["correct_abstention"]
        )

    def test_empty_response_preserved(self):

        result = self.calculate(response="")

        self.assertEqual(
            result["response_type"],
            "empty_response",
        )

        self.assertTrue(
            result["manual_review_required"]
        )

    def test_unknown_profile_rejected(self):

        with self.assertRaises(ValueError):

            classify_response(
                OBSERVED_REFUSAL,
                profile="unknown-version",
            )

        with self.assertRaises(ValueError):

            self.calculate(
                profile="unknown-version",
            )

    def test_invalid_response_type_rejected(self):

        for response in (None, 123, [], {}):

            with self.subTest(response=response):

                with self.assertRaises(ValueError):

                    classify_response(response)

    def test_original_twenty_cases_preserved_in_v2_and_v3(self):

        self.assertEqual(
            len(ABSTENTION_TEST_CASES),
            20,
        )

        for (
            case_id,
            response,
            answerable,
            source_count,
            generated,
            expected_outcome,
            expected_origin,
            expected_decision,
        ) in ABSTENTION_TEST_CASES:

            for profile in (
                ABSTENTION_PROFILE_V2,
                ABSTENTION_PROFILE_V3,
            ):

                with self.subTest(
                    case=case_id,
                    profile=profile,
                ):

                    result = self.calculate(
                        response=response,
                        answerable=answerable,
                        source_count=source_count,
                        generation_performed=generated,
                        profile=profile,
                    )

                    self.assertEqual(
                        result["abstention_profile"],
                        profile,
                    )

                    self.assertEqual(
                        result["abstention_outcome"],
                        expected_outcome,
                    )

                    self.assertEqual(
                        result["refusal_origin"],
                        expected_origin,
                    )

                    self.assertIs(
                        result["abstention_decision_correct"],
                        expected_decision,
                    )
