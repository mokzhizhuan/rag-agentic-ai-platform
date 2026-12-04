
import json

from django.test import SimpleTestCase

from .context import (
    build_rag_context,
    MAX_PASSAGES,
    MAX_PASSAGE_CHARS,
    MAX_REQUEST_CHARS,
)


class LangflowContextTests(SimpleTestCase):

    def passage(self, text="Synthetic evidence.", index=0):

        return {
            "document_id": index + 1,
            "filename": "synthetic-test.txt",
            "page": None,
            "chunk_index": index,
            "similarity": 0.95,
            "text": text,
        }

    def test_empty_passages(self):

        request_text, sources = build_rag_context(
            "Find information.",
            [],
        )

        self.assertEqual(request_text, "")
        self.assertEqual(sources, [])

    def test_maximum_passage_count(self):

        passages = [
            self.passage(index=i)
            for i in range(10)
        ]

        request_text, sources = build_rag_context(
            "Find information.",
            passages,
        )

        payload = json.loads(request_text)

        self.assertEqual(
            len(payload["source_passages"]),
            MAX_PASSAGES,
        )

        self.assertEqual(
            len(sources),
            MAX_PASSAGES,
        )

    def test_passage_text_truncated(self):

        request_text, sources = build_rag_context(
            "Find information.",
            [self.passage("x" * 5000)],
        )

        payload = json.loads(request_text)

        self.assertEqual(
            len(payload["source_passages"][0]["text"]),
            MAX_PASSAGE_CHARS,
        )

        self.assertEqual(
            len(sources[0]["excerpt"]),
            600,
        )

    def test_blank_passages_skipped(self):

        passages = [
            self.passage("   ", index=0),
            self.passage("Valid evidence.", index=1),
        ]

        request_text, sources = build_rag_context(
            "Find information.",
            passages,
        )

        payload = json.loads(request_text)

        self.assertEqual(len(sources), 1)

        self.assertEqual(
            sources[0]["citation"],
            1,
        )

        self.assertEqual(
            payload["source_passages"][0]["citation"],
            1,
        )

    def test_invalid_questions(self):

        for question in (
            None,
            123,
            [],
            "",
            " ",
            "a",
            "x" * 1001,
        ):

            with self.subTest(question=question):

                with self.assertRaises(ValueError):

                    build_rag_context(
                        question,
                        [self.passage()],
                    )

    def test_invalid_passage_container(self):

        for passages in (None, {}, "invalid"):

            with self.subTest(passages=passages):

                with self.assertRaises(ValueError):

                    build_rag_context(
                        "Find information.",
                        passages,
                    )

    def test_invalid_passage_structure(self):

        for passage in (None, "invalid", 123):

            with self.subTest(passage=passage):

                with self.assertRaises(ValueError):

                    build_rag_context(
                        "Find information.",
                        [passage],
                    )

    def test_invalid_source_text(self):

        for text in (None, 123, []):

            with self.subTest(text=text):

                with self.assertRaises(ValueError):

                    build_rag_context(
                        "Find information.",
                        [self.passage(text)],
                    )

    def test_unicode_and_json_escaping(self):

        evidence = (
            'Database: PostgreSQL. '
            'Unicode: 中文. '
            'Quoted value: "example".\n'
            'Path: C:\\test'
        )

        request_text, sources = build_rag_context(
            "Find information.",
            [self.passage(evidence)],
        )

        payload = json.loads(request_text)

        self.assertEqual(
            payload["source_passages"][0]["text"],
            evidence,
        )

    def test_normal_payload_within_limit(self):

        passages = [
            self.passage(
                "x" * MAX_PASSAGE_CHARS,
                index=i,
            )
            for i in range(MAX_PASSAGES)
        ]

        request_text, sources = build_rag_context(
            "q" * 1000,
            passages,
        )

        self.assertLessEqual(
            len(request_text),
            MAX_REQUEST_CHARS,
        )

    def test_oversized_serialized_payload_rejected(self):

        # JSON escaping can increase the serialized size.
        passages = [
            self.passage(
                '"' * MAX_PASSAGE_CHARS,
                index=i,
            )
            for i in range(MAX_PASSAGES)
        ]

        with self.assertRaises(ValueError):

            build_rag_context(
                "q" * 1000,
                passages,
            )
