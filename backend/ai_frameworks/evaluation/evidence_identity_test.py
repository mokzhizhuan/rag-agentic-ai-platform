from unittest import TestCase

from .guarded_metrics import EvaluationValidationError

from .evidence_identity import (
    EVIDENCE_PROFILE,
    build_evidence_map,
    resolve_evidence_ids,
)


class EvidenceIdentityTests(TestCase):

    def test_single_paragraph(self):

        self.assertEqual(
            build_evidence_map("The server stores files."),
            {"E001": "The server stores files."},
        )

    def test_multiple_paragraphs(self):

        self.assertEqual(
            build_evidence_map("First fact.\n\nSecond fact."),
            {
                "E001": "First fact.",
                "E002": "Second fact.",
            },
        )

    def test_internal_line_break_preserved(self):

        text = (
            "The platform generates\n"
            "local 768-dimensional embeddings."
        )

        self.assertEqual(
            build_evidence_map(text)["E001"],
            text,
        )

    def test_crlf_paragraphs(self):

        self.assertEqual(
            build_evidence_map(
                "First fact.\r\n\r\nSecond fact."
            ),
            {
                "E001": "First fact.",
                "E002": "Second fact.",
            },
        )

    def test_whitespace_only_paragraph(self):

        self.assertEqual(
            build_evidence_map(
                "First fact.\n\n   \n\nSecond fact."
            ),
            {
                "E001": "First fact.",
                "E002": "Second fact.",
            },
        )

    def test_empty_evidence(self):

        self.assertEqual(
            build_evidence_map("   \n\n"),
            {},
        )

    def test_invalid_evidence_type(self):

        with self.assertRaises(TypeError):
            build_evidence_map(None)

    def test_deterministic_ids(self):

        text = "First fact.\n\nSecond fact."

        self.assertEqual(
            build_evidence_map(text),
            build_evidence_map(text),
        )

    def test_duplicate_paragraphs_retained(self):

        self.assertEqual(
            build_evidence_map("Fact.\n\nFact."),
            {
                "E001": "Fact.",
                "E002": "Fact.",
            },
        )

    def test_negation_preserved(self):

        text = "The server does not encrypt files."

        self.assertEqual(
            build_evidence_map(text)["E001"],
            text,
        )

    def test_condition_preserved(self):

        text = (
            "The motor operates at 25 degrees Celsius "
            "only when the valve is open."
        )

        self.assertEqual(
            build_evidence_map(text)["E001"],
            text,
        )

    def test_numeric_precision_preserved(self):

        text = (
            "The temperature is -15.5 degrees Celsius."
        )

        self.assertEqual(
            build_evidence_map(text)["E001"],
            text,
        )

    def test_resolve_single_id(self):

        evidence_map = {"E001": "Original fact."}

        self.assertEqual(
            resolve_evidence_ids(
                evidence_map, ["E001"], True
            ),
            ["Original fact."],
        )

    def test_resolve_multiple_ids(self):

        evidence_map = {
            "E001": "First fact.",
            "E002": "Second fact.",
        }

        self.assertEqual(
            resolve_evidence_ids(
                evidence_map, ["E002", "E001"]
            ),
            ["Second fact.", "First fact."],
        )

    def test_unknown_id_rejected(self):

        with self.assertRaises(EvaluationValidationError):

            resolve_evidence_ids(
                {"E001": "Fact."},
                ["E999"],
            )

    def test_duplicate_id_rejected(self):

        with self.assertRaises(EvaluationValidationError):

            resolve_evidence_ids(
                {"E001": "Fact."},
                ["E001", "E001"],
            )

    def test_missing_required_evidence(self):

        with self.assertRaises(EvaluationValidationError):

            resolve_evidence_ids(
                {"E001": "Fact."},
                [],
                require_evidence=True,
            )

    def test_optional_empty_evidence(self):

        self.assertEqual(
            resolve_evidence_ids({}, []),
            [],
        )

    def test_invalid_id_type(self):

        with self.assertRaises(EvaluationValidationError):

            resolve_evidence_ids(
                {"E001": "Fact."},
                [1],
            )

    def test_invalid_id_container(self):

        with self.assertRaises(EvaluationValidationError):

            resolve_evidence_ids(
                {"E001": "Fact."},
                "E001",
            )

    def test_too_many_ids(self):

        evidence_map = {
            f"E{i:03d}": f"Fact {i}."
            for i in range(1, 6)
        }

        with self.assertRaises(EvaluationValidationError):

            resolve_evidence_ids(
                evidence_map,
                list(evidence_map),
            )

    def test_blank_passage_rejected(self):

        with self.assertRaises(EvaluationValidationError):

            resolve_evidence_ids(
                {"E001": " "},
                ["E001"],
            )

    def test_input_map_unchanged(self):

        evidence_map = {"E001": "Fact."}

        before = evidence_map.copy()

        resolve_evidence_ids(
            evidence_map,
            ["E001"],
        )

        self.assertEqual(evidence_map, before)

    def test_profile(self):

        self.assertEqual(
            EVIDENCE_PROFILE,
            "evidence-paragraph-id-v1",
        )
