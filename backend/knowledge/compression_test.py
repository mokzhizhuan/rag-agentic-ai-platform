from unittest import TestCase
from .compression import compress_passages


class CompressionTests(TestCase):
    def test_offsets_and_evidence(self):
        text = 'Unrelated start. Bluebird uses Keycloak. It does not use Auth0. Extra detail. More details.'
        row = {'chunk_id': 1, 'text': text, 'document_id': 2}
        out = compress_passages('Bluebird Keycloak', [row], max_chars=70)
        r = out['passages'][0]
        self.assertEqual(r['text'], text)
        self.assertEqual(r['document_id'], 2)
        self.assertIn('does not use Auth0', r['compressed_text'])
        self.assertEqual(r['compressed_text'], '\n'.join(text[s['start']:s['end']] for s in r['source_spans']))
        self.assertNotIn('compressed_text', row)

    def test_global_budget(self):
        rows = [{'chunk_id': i, 'text': 'Bluebird uses Keycloak.'} for i in range(3)]
        out = compress_passages('Bluebird', rows, max_chars=45)
        self.assertLessEqual(len(out['context']), 45)
        self.assertEqual(len(out['passages']), 1)
        self.assertEqual(out['omitted_count'], 2)

    def test_no_overlap_fallback(self):
        out = compress_passages('database', [{'chunk_id': 1, 'text': 'PostgreSQL.'}])
        self.assertEqual(out['context'], 'PostgreSQL.')

    def test_oversize_sentence_not_cut(self):
        out = compress_passages('Bluebird', [{'chunk_id': 1, 'text': 'Bluebird does not use Auth0.'}], max_chars=12)
        self.assertEqual(out['context'], '')
        self.assertEqual(out['omitted_count'], 1)

    def test_empty(self):
        out = compress_passages('Bluebird', [])
        self.assertEqual(out['context_chars'], 0)
        self.assertEqual(out['retained_fraction'], 0)

    def test_invalid(self):
        for budget in (0, True, 12001):
            with self.assertRaises(ValueError):
                compress_passages('Bluebird', [], max_chars=budget)
        with self.assertRaises(ValueError):
            compress_passages('Bluebird', [{'chunk_id': 1, 'text': 'a'}]*2)
