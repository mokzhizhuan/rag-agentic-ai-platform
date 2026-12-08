import unittest
from .advanced_chunking import advanced_chunks, sentence_units


class AdvancedChunkingTests(unittest.TestCase):
    def test_semantic_boundary(self):
        text = 'Authentication uses Keycloak. Authentication uses tokens. Database uses PostgreSQL.'
        chunks = advanced_chunks(text, 'semantic', lambda xs: [[1,0] if 'Authentication' in x else [0,1] for x in xs])
        self.assertEqual(len(chunks), 2)
        self.assertIn('tokens', chunks[0][0])
        for chunk, meta in chunks:
            self.assertEqual(chunk, text[meta['start']:meta['end']])

    def test_hierarchy(self):
        text = ('A' * 300 + '. ') * 9
        chunks = advanced_chunks(text, 'hierarchical')
        self.assertGreater(len(chunks), 2)
        for chunk, meta in chunks:
            self.assertLessEqual(len(chunk), 500)
            self.assertLessEqual(len(meta['parent_text']), 2000)
            self.assertEqual(meta['parent_text'], text[meta['parent_start']:meta['parent_end']])
            self.assertEqual(chunk, text[meta['start']:meta['end']])
            self.assertLessEqual(meta['parent_start'], meta['start'])
            self.assertGreaterEqual(meta['parent_end'], meta['end'])

    def test_long_unit(self):
        text = 'X' * 1201
        spans = sentence_units(text)
        self.assertEqual(''.join(text[a:b] for a,b in spans), text)
        self.assertTrue(all(b-a <= 500 for a,b in spans))

    def test_blank(self):
        self.assertEqual(advanced_chunks(' \n ', 'hierarchical'), [])

    def test_invalid_vectors(self):
        for vectors in ([], [[0,0]], [[float('nan'),1]]):
            with self.assertRaises(ValueError):
                advanced_chunks('Hello.', 'semantic', lambda _: vectors)

    def test_batching(self):
        calls = []
        def embed(xs):
            calls.append(len(xs))
            return [[1,0] for _ in xs]
        advanced_chunks('Hello. ' * 25, 'semantic', embed)
        self.assertEqual(calls, [12,12,1])

    def test_budget(self):
        with self.assertRaises(ValueError):
            sentence_units('Hi. ' * 2001)
