from unittest import TestCase

from .extraction_integrity import (
    inspect_extraction,
)

from .extraction_integrity_v2 import (
    inspect_extraction_v2,
    prepare_attribution_text,
)

from .extraction_conditional import (
    build_conditional_candidate,
)


class IntegrityV2Tests(TestCase):

    def issues(self, response, claims):

        return {
            (issue.code, issue.value)
            for issue in inspect_extraction_v2(
                response, claims
            ).issues
        }

    def test_trailing_section(self):

        self.assertEqual(
            self.issues(
                "The motor consumes 500 watts, "
                "as stated in Section 8. [2]",
                ["The motor consumes 500 watts."],
            ),
            set(),
        )

    def test_long_section_attribution(self):

        self.assertEqual(
            self.issues(
                "The gateway protects credentials, "
                "as stated in SECTION 4 of the "
                "provided source passages. [1]",
                ["The gateway protects credentials."],
            ),
            set(),
        )

    def test_attribution_without_citation(self):

        self.assertEqual(
            prepare_attribution_text(
                "The server stores logs, "
                "as stated in Section 9."
            ),
            "The server stores logs.",
        )

    def test_meaningful_section_number(self):

        self.assertIn(
            ("potential_missing_number", "5"),
            self.issues(
                "Section 5 contains inspection procedures.",
                ["The section contains inspection procedures."],
            ),
        )

    def test_meaningful_quantity(self):

        self.assertIn(
            ("potential_missing_number", "3"),
            self.issues(
                "Section 5 contains three inspection procedures.",
                ["Section 5 contains inspection procedures."],
            ),
        )

    def test_negative_number(self):

        self.assertIn(
            ("potential_missing_number", "-15"),
            self.issues(
                "The temperature is -15 degrees Celsius.",
                ["The temperature is 15 degrees Celsius."],
            ),
        )

    def test_referential_number_not_suppressed(self):

        self.assertIn(
            ("potential_missing_number", "2"),
            self.issues(
                "There are differences between the two.",
                ["There are differences."],
            ),
        )

    def test_missing_qualifier(self):

        self.assertIn(
            ("potential_missing_qualifier", "local"),
            self.issues(
                "The service generates local embeddings.",
                ["The service generates embeddings."],
            ),
        )

    def test_missing_method(self):

        self.assertIn(
            ("potential_missing_method", "Model X"),
            self.issues(
                "The system generates embeddings using Model X.",
                ["The system generates embeddings."],
            ),
        )

    def test_original_v1_unchanged(self):

        response = (
            "The motor consumes 500 watts, "
            "as stated in Section 8. [2]"
        )

        claims = ["The motor consumes 500 watts."]

        old = inspect_extraction(response, claims)

        new = inspect_extraction_v2(response, claims)

        self.assertTrue(old.review_required)
        self.assertFalse(new.review_required)

        self.assertEqual(
            old.profile,
            "extraction-integrity-v1",
        )

        self.assertEqual(
            new.profile,
            "extraction-integrity-v2",
        )

    def test_nonterminal_attribution_preserved(self):

        response = (
            "The motor operates, as stated in Section 8. "
            "Section 9 contains additional restrictions."
        )

        self.assertEqual(
            prepare_attribution_text(response),
            response,
        )

    def test_input_unchanged(self):

        claims = [
            "The device stores logs, "
            "as stated in Section 8."
        ]

        before = claims.copy()

        inspect_extraction_v2(
            "The device stores logs.",
            claims,
        )

        self.assertEqual(claims, before)


class ConditionalPreservationTests(TestCase):

    def test_split_condition_candidate(self):

        response = (
            "The pump operates at 25 degrees Celsius "
            "only when the valve is open."
        )

        claims = [
            "The pump operates at 25 degrees Celsius.",
            "The pump operates only when the valve is open.",
        ]

        result = build_conditional_candidate(
            response, claims
        )

        self.assertEqual(
            result.status,
            "candidate_available",
        )

        self.assertEqual(
            result.candidate_claims,
            (response,),
        )

        self.assertEqual(
            result.original_claims,
            tuple(claims),
        )

    def test_preserved_condition(self):

        response = (
            "The server runs only when the switch is on."
        )

        result = build_conditional_candidate(
            response, [response]
        )

        self.assertEqual(result.status, "unchanged")

    def test_unless_condition(self):

        response = (
            "The server runs unless maintenance is active."
        )

        result = build_conditional_candidate(
            response,
            ["The server runs."],
        )

        self.assertEqual(
            result.candidate_claims,
            (response,),
        )

    def test_only_if_condition(self):

        response = (
            "The motor operates only if power is available."
        )

        result = build_conditional_candidate(
            response,
            ["The motor operates."],
        )

        self.assertEqual(
            result.status,
            "candidate_available",
        )

    def test_multiple_sentences(self):

        result = build_conditional_candidate(
            "The server runs only when power is available. "
            "The server stores records.",
            ["The server runs."],
        )

        self.assertEqual(result.status, "manual_review")

    def test_multiline_response(self):

        result = build_conditional_candidate(
            "The server runs only when\npower is available.",
            ["The server runs."],
        )

        self.assertEqual(result.status, "manual_review")

    def test_citation_response(self):

        result = build_conditional_candidate(
            "The server runs only when power is available. [1]",
            ["The server runs."],
        )

        self.assertEqual(result.status, "manual_review")

    def test_quoted_response(self):

        result = build_conditional_candidate(
            'The manual states "Run only when power is available."',
            ["The server runs."],
        )

        self.assertEqual(result.status, "manual_review")

    def test_empty_extraction(self):

        result = build_conditional_candidate(
            "The motor runs only when power is available.",
            [],
        )

        self.assertEqual(result.status, "manual_review")

        self.assertEqual(result.candidate_claims, ())

    def test_substantive_negation(self):

        response = "The server does not encrypt files."

        result = build_conditional_candidate(
            response, [response]
        )

        self.assertEqual(result.status, "unchanged")

    def test_uncertain_statement(self):

        response = (
            "The server may support 200 concurrent requests."
        )

        result = build_conditional_candidate(
            response, [response]
        )

        self.assertEqual(result.status, "unchanged")

    def test_decimal_response_deferred(self):

        result = build_conditional_candidate(
            "The pressure is 2.5 bar only when the valve is open.",
            ["The pressure is 2.5 bar."],
        )

        self.assertEqual(result.status, "manual_review")

    def test_input_preservation(self):

        claims = ["The motor operates."]

        before = claims.copy()

        build_conditional_candidate(
            "The motor operates only when power is available.",
            claims,
        )

        self.assertEqual(claims, before)

    def test_candidate_idempotence(self):

        response = (
            "The motor operates only when power is available."
        )

        first = build_conditional_candidate(
            response,
            ["The motor operates."],
        )

        second = build_conditional_candidate(
            response,
            first.candidate_claims,
        )

        self.assertEqual(second.status, "unchanged")

        self.assertEqual(
            first.candidate_claims,
            second.candidate_claims,
        )

    def test_profile(self):

        result = build_conditional_candidate(
            "The motor operates.",
            ["The motor operates."],
        )

        self.assertEqual(
            result.profile,
            "conditional-preservation-v1",
        )
