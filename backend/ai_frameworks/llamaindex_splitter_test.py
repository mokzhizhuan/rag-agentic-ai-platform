
import unittest

from unittest.mock import patch

from ai_frameworks.llamaindex_splitter import (
    split_text_llamaindex,
    get_text_splitter,
)


class LlamaIndexSplitterTests(unittest.TestCase):

    def test_empty_text(self):
        self.assertEqual(
            split_text_llamaindex(""),
            [],
        )

    def test_whitespace_text(self):
        self.assertEqual(
            split_text_llamaindex(" \n\t "),
            [],
        )

    def test_short_document(self):
        text = (
            "PostgreSQL supports vector similarity "
            "search through pgvector."
        )

        chunks = split_text_llamaindex(text)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0], text)

    @patch.dict(
        "os.environ",
        {
            "RAG_LLAMAINDEX_CHUNK_SIZE": "64",
            "RAG_LLAMAINDEX_CHUNK_OVERLAP": "12",
        },
    )
    def test_long_document(self):
        text = " ".join(
            f"Sentence {i} describes document retrieval."
            for i in range(100)
        )

        chunks = split_text_llamaindex(text)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(chunk.strip() for chunk in chunks))
        self.assertIn("Sentence 0 ", chunks[0])
        self.assertIn("Sentence 99 ", chunks[-1])

    def test_separator_cleaning(self):
        text = (
            "Document heading\n"
            "====================\n"
            "Keycloak provides authentication."
        )

        chunks = split_text_llamaindex(text)

        combined = " ".join(chunks)

        self.assertNotIn("========", combined)
        self.assertIn("Keycloak", combined)

    @patch.dict(
        "os.environ",
        {
            "RAG_LLAMAINDEX_CHUNK_SIZE": "64",
            "RAG_LLAMAINDEX_CHUNK_OVERLAP": "64",
        },
    )
    def test_invalid_overlap(self):
        with self.assertRaises(ValueError):
            get_text_splitter()

    @patch.dict(
        "os.environ",
        {
            "RAG_LLAMAINDEX_CHUNK_SIZE": "0",
            "RAG_LLAMAINDEX_CHUNK_OVERLAP": "0",
        },
    )
    def test_invalid_chunk_size(self):
        with self.assertRaises(ValueError):
            get_text_splitter()


if __name__ == "__main__":
    unittest.main()
