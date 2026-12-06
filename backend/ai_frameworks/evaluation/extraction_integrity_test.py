from unittest import TestCase

from .extraction_integrity import (
    INTEGRITY_PROFILE,
    extract_numbers,
    inspect_extraction,
)


class ExtractionIntegrityTests(TestCase):

    def issues(self, response, claims):

        result = inspect_extraction(
            response,
            claims,
        )

        return {
            (issue.code, issue.value)
            for issue in result.issues
        }

    def test_missing_digit_number(self):

        self.assertIn(
            ("potential_missing_number", "500"),
            self.issues(
                "The motor consumes 500 watts.",
                ["The motor consumes electricity."],
            ),
        )

    def test_missing_number_word(self):

        self.assertIn(
            ("potential_missing_number", "3"),
            self.issues(
                "Section 5 contains three inspection procedures.",
                ["Section 5 contains inspection procedures."],
            ),
        )

    def test_number_word_to_digit(self):

        self.assertEqual(
            self.issues(
                "The archive stores three records.",
                ["The archive stores 3 records."],
            ),
            set(),
        )

    def test_negative_number_preserved(self):

        self.assertEqual(
            self.issues(
                "The temperature is -15 degrees Celsius.",
                ["The temperature is -15 degrees Celsius."],
            ),
            set(),
        )

    def test_negative_sign_lost(self):

        issues = self.issues(
            "The temperature is -15 degrees Celsius.",
            ["The temperature is 15 degrees Celsius."],
        )

        self.assertIn(
            ("potential_missing_number", "-15"),
            issues,
        )

        self.assertIn(
            ("potential_new_number", "15"),
            issues,
        )

    def test_new_number(self):

        self.assertIn(
            ("potential_new_number", "100"),
            self.issues(
                "The server stores records.",
                ["The server stores 100 records."],
            ),
        )

    def test_decimal(self):

        self.assertEqual(
            extract_numbers("The pressure is 2.5 bar."),
            {"2.5"},
        )

    def test_missing_local_qualifier(self):

        self.assertIn(
            ("potential_missing_qualifier", "local"),
            self.issues(
                "The system generates local embeddings.",
                ["The system generates embeddings."],
            ),
        )

    def test_missing_private_qualifier(self):

        self.assertIn(
            ("potential_missing_qualifier", "private"),
            self.issues(
                "The server uses a private network.",
                ["The server uses a network."],
            ),
        )

    def test_preserved_public_qualifier(self):

        self.assertEqual(
            self.issues(
                "The firewall protects records from public exposure.",
                ["The firewall protects records from public exposure."],
            ),
            set(),
        )

    def test_missing_method(self):

        self.assertIn(
            ("potential_missing_method", "Model X"),
            self.issues(
                "The system generates local embeddings using Model X.",
                ["The system generates local embeddings."],
            ),
        )

    def test_preserved_method(self):

        self.assertEqual(
            self.issues(
                "The system generates embeddings using Model X.",
                ["Model X generates embeddings."],
            ),
            set(),
        )

    def test_missing_via_method(self):

        self.assertIn(
            ("potential_missing_method", "MQTT"),
            self.issues(
                "The sensor sends data via MQTT.",
                ["The sensor sends data."],
            ),
        )

    def test_method_identifier_boundary(self):

        self.assertIn(
            ("potential_missing_method", "Model X"),
            self.issues(
                "The system generates embeddings using Model X.",
                ["The system generates embeddings using Model XY."],
            ),
        )

    def test_split_condition(self):

        self.assertIn(
            (
                "potential_condition_scope_change",
                "only when",
            ),
            self.issues(
                "The pump operates at 25 degrees Celsius "
                "only when the valve is open.",
                [
                    "The pump operates at 25 degrees Celsius.",
                    "The pump operates only when the valve is open.",
                ],
            ),
        )

    def test_preserved_condition(self):

        response = (
            "The pump operates at 25 degrees Celsius "
            "only when the valve is open."
        )

        self.assertEqual(
            self.issues(response, [response]),
            set(),
        )

    def test_unless_condition(self):

        self.assertIn(
            (
                "potential_condition_scope_change",
                "unless",
            ),
            self.issues(
                "The server runs unless maintenance is active.",
                ["The server runs."],
            ),
        )

    def test_trailing_citations_not_numbers(self):

        self.assertEqual(
            extract_numbers(
                "The motor consumes 500 watts. [1], [3]"
            ),
            {"500"},
        )

    def test_meaningful_array_index(self):

        self.assertEqual(
            extract_numbers(
                "The array element at index [3] contains 42."
            ),
            {"3", "42"},
        )

    def test_meaningful_reference(self):

        self.assertEqual(
            extract_numbers(
                "Reference [3] describes the shutdown procedure."
            ),
            {"3"},
        )

    def test_source_prefix(self):

        self.assertEqual(
            extract_numbers(
                "According to SECTION 4, the motor consumes 500 watts."
            ),
            {"500"},
        )

    def test_numbered_list(self):

        self.assertEqual(
            extract_numbers(
                "Capabilities:\n"
                "1. Model integration\n"
                "2. Text splitting"
            ),
            set(),
        )

    def test_empty_claim_list(self):

        result = inspect_extraction(
            "I cannot fully answer that.",
            [],
        )

        self.assertFalse(result.review_required)

    def test_input_unchanged(self):

        response = "The motor consumes 500 watts."

        claims = ["The motor consumes electricity."]

        original = claims.copy()

        inspect_extraction(response, claims)

        self.assertEqual(claims, original)

    def test_invalid_response(self):

        with self.assertRaises(TypeError):
            inspect_extraction(None, [])

    def test_invalid_claim_container(self):

        with self.assertRaises(TypeError):
            inspect_extraction("Example.", "Example.")

    def test_invalid_claim(self):

        with self.assertRaises(TypeError):
            inspect_extraction("Example.", [None])

    def test_profile(self):

        result = inspect_extraction("Example.", [])

        self.assertEqual(
            result.profile,
            INTEGRITY_PROFILE,
        )
