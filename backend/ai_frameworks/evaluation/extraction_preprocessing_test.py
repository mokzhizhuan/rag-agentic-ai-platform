from unittest import TestCase

from .extraction_preprocessing import (
    PREPROCESSING_PROFILE,
    preprocess_extraction_input,
)


class ExtractionPreprocessingTests(TestCase):

    def assert_unchanged(self, text):

        result = preprocess_extraction_input(text)

        self.assertEqual(result.text, text)
        self.assertFalse(result.changed)
        self.assertIsNone(result.removed_prefix)

    def test_mixed_refusal(self):

        result = preprocess_extraction_input(
            "I cannot fully answer that. "
            "The archive stores images and timestamps."
        )

        self.assertTrue(result.changed)

        self.assertEqual(
            result.text,
            "The archive stores images and timestamps.",
        )

        self.assertEqual(
            result.removed_prefix,
            "I cannot fully answer that.",
        )

    def test_uploaded_document_refusal(self):

        result = preprocess_extraction_input(
            "I could not find enough information in your "
            "uploaded documents to answer that. "
            "The database stores application records."
        )

        self.assertTrue(result.changed)

        self.assertEqual(
            result.text,
            "The database stores application records.",
        )

    def test_short_refusal_prefix(self):

        result = preprocess_extraction_input(
            "I could not find enough information to answer that. "
            "The server uses encryption."
        )

        self.assertEqual(
            result.text,
            "The server uses encryption.",
        )

    def test_pure_refusal(self):

        self.assert_unchanged(
            "I could not find enough information to answer that."
        )

    def test_pure_refusal_with_whitespace(self):

        self.assert_unchanged(
            "I cannot fully answer that.   "
        )

    def test_substantive_negation(self):

        self.assert_unchanged(
            "The server does not support external connections."
        )

    def test_uncertainty(self):

        self.assert_unchanged(
            "The service may support 200 concurrent requests."
        )

    def test_condition(self):

        self.assert_unchanged(
            "The pump operates at 25 degrees Celsius "
            "only when the valve is open."
        )

    def test_negative_number(self):

        self.assert_unchanged(
            "The temperature is -15 degrees Celsius."
        )

    def test_array_index(self):

        self.assert_unchanged(
            "The array element at index [3] contains 42."
        )

    def test_meaningful_reference(self):

        self.assert_unchanged(
            "Reference [3] describes the shutdown procedure."
        )

    def test_quoted_refusal(self):

        self.assert_unchanged(
            'The report contains the sentence '
            '"I cannot fully answer that."'
        )

    def test_refusal_not_at_start(self):

        self.assert_unchanged(
            "The system stores records. "
            "I cannot fully answer that."
        )

    def test_unrecognized_refusal(self):

        self.assert_unchanged(
            "I am unsure about the capacity. "
            "The server stores records."
        )

    def test_missing_sentence_boundary(self):

        self.assert_unchanged(
            "I cannot fully answer that.The archive stores logs."
        )

    def test_leading_whitespace(self):

        result = preprocess_extraction_input(
            "  I cannot fully answer that.\n"
            "The archive stores logs."
        )

        self.assertEqual(
            result.text,
            "The archive stores logs.",
        )

        self.assertTrue(result.changed)

    def test_empty_string(self):

        self.assert_unchanged("")

    def test_invalid_input(self):

        with self.assertRaises(TypeError):
            preprocess_extraction_input(None)

    def test_profile(self):

        result = preprocess_extraction_input("Example.")

        self.assertEqual(
            result.profile,
            PREPROCESSING_PROFILE,
        )

    def test_original_response_preserved(self):

        original = (
            "I cannot fully answer that. "
            "The archive stores logs."
        )

        result = preprocess_extraction_input(original)

        self.assertNotEqual(result.text, original)

        self.assertEqual(
            original,
            "I cannot fully answer that. "
            "The archive stores logs.",
        )
