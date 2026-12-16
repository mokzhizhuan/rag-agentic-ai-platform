"""Pure unit tests; no database, network, Django setup or provider credentials."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from . import retrieval_security as sec


class RetrievalSecurityTests(unittest.TestCase):
    def test_query_bounds(self):
        self.assertEqual(sec.validate_query('  OK  '), 'OK')
        self.assertEqual(len(sec.validate_query('x' * 1000)), 1000)
        for q in ('', 'x', 'x' * 1001, None, 42):
            with self.subTest(q=type(q).__name__), self.assertRaises(ValueError):
                sec.validate_query(q)

    def test_top_k_bounds(self):
        for k in (1, 20):
            sec.validate_search_options(k, .15)
        for k in (0, 21, True, '2', 2.0):
            with self.subTest(k=k), self.assertRaises(ValueError):
                sec.validate_search_options(k, .15)

    def test_threshold_bounds(self):
        for t in (-1, 0, 1):
            sec.validate_search_options(2, t)
        for t in (True, None, '0.1', float('nan'), float('inf'), -2, 2, 10**1000):
            with self.subTest(t=type(t).__name__), self.assertRaises(ValueError):
                sec.validate_search_options(2, t)

    def test_valid_vector(self):
        self.assertEqual(sec.validate_vector((1., 0., -1.)), [1., 0., -1.])

    def test_invalid_vectors(self):
        for v in ([], [0, 0], [True], ['1'], [float('nan')], [float('inf')],
                  [10**1000], [[1]], None, [1]*4097):
            with self.subTest(v=type(v).__name__), self.assertRaises(ValueError):
                sec.validate_vector(v)

    def test_batch_count(self):
        with self.assertRaises(ValueError):
            sec.validate_embedding_batch([[1]], 2)

    def test_batch_dimensions(self):
        with self.assertRaises(ValueError):
            sec.validate_embedding_batch([[1], [1, 2]], 2)

    def test_valid_batch(self):
        self.assertEqual(sec.validate_embedding_batch([[1, 0], [0, 1]], 2), [[1, 0], [0, 1]])

    def test_provider_response_order(self):
        self.assertEqual(sec.ordered_openai_vectors([{'index':1,'embedding':[2]}, {'index':0,'embedding':[1]}], 2), [[1], [2]])

    def test_provider_duplicate_index(self):
        with self.assertRaises(ValueError):
            sec.ordered_openai_vectors([{'index':0,'embedding':[1]}, {'index':0,'embedding':[2]}], 2)

    def test_provider_invalid_index(self):
        for index in (True, -1, 1, '0'):
            with self.subTest(index=index), self.assertRaises(ValueError):
                sec.ordered_openai_vectors([{'index':index,'embedding':[1]}], 1)

    def test_local_provider(self):
        self.assertEqual(sec.require_local_embedding(('ollama','m')), ('ollama','m'))
        with self.assertRaises(ValueError):
            sec.require_local_embedding(('openai','m'))

    def test_configured_external_provider_is_preserved(self):
        self.assertEqual(sec.require_embedding_configuration(('openai','synthetic')), ('openai','synthetic'))

    def test_configuration_drift(self):
        with self.assertRaises(ValueError):
            sec.require_local_embedding(('ollama','new'), expected=('ollama','old'))


class EvidenceAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.cfg = ('ollama','synthetic-model')
        self.config = patch.object(sec, '_embedding_config', return_value=self.cfg).start()
        self.scope = patch.object(sec, '_authorized_queryset').start()
        self.addCleanup(patch.stopall)
        self.row = SimpleNamespace(document_id=1, index=0, page=2, text='synthetic A', document=SimpleNamespace(filename='a.txt'))
        self.passage = dict(document_id=1, chunk_index=0, text='synthetic A', similarity=.5, filename='untrusted', page=999, injected='discard')
        self.scope.return_value.get.return_value = self.row

    def authorize(self, passages=None, scope=None):
        return sec.reauthorize_passages([self.passage] if passages is None else passages, 'owner-A', scope, expected=self.cfg)

    def test_owner_wide_canonical_metadata(self):
        result = self.authorize()
        self.scope.assert_called_once_with('owner-A', None, *self.cfg)
        self.assertEqual(result, [dict(document_id=1, chunk_index=0, page=2, text='synthetic A', similarity=.5, filename='a.txt')])

    def test_explicit_scope_snapshot(self):
        self.authorize(scope=[1])
        self.scope.assert_called_once_with('owner-A', (1,), *self.cfg)

    def test_foreign_scope_rejected_by_scoped_lookup(self):
        self.scope.side_effect = ValueError('private details')
        with self.assertRaisesRegex(ValueError, '^Unable to reauthorize retrieved evidence\\.$'):
            self.authorize(scope=[2])

    def test_missing_or_foreign_chunk(self):
        self.scope.return_value.get.side_effect = LookupError('private details')
        with self.assertRaisesRegex(ValueError, '^Unable to reauthorize retrieved evidence\\.$'):
            self.authorize()

    def test_mutated_evidence(self):
        self.row.text = 'changed'
        with self.assertRaises(ValueError):
            self.authorize()

    def test_mismatched_identity(self):
        self.row.document_id = 2
        with self.assertRaises(ValueError):
            self.authorize()

    def test_duplicate_evidence(self):
        with self.assertRaises(ValueError):
            self.authorize([self.passage, self.passage])

    def test_invalid_evidence_id(self):
        self.passage['document_id'] = True
        with self.assertRaises(ValueError):
            self.authorize()

    def test_invalid_similarity(self):
        self.passage['similarity'] = float('nan')
        with self.assertRaises(ValueError):
            self.authorize()

    def test_evidence_limit(self):
        with self.assertRaises(ValueError):
            self.authorize([self.passage] * 21)
        self.scope.assert_not_called()

    def test_empty_evidence(self):
        self.assertEqual(self.authorize([]), [])
        self.scope.assert_not_called()

    def test_external_provider_before_lookup(self):
        self.config.return_value = ('openai','synthetic')
        with self.assertRaises(ValueError):
            self.authorize()
        self.scope.assert_not_called()

    def test_standard_external_configuration_reauthorizes_with_matching_scope(self):
        self.config.return_value = ('openai', 'synthetic')
        result = sec.reauthorize_passages([self.passage], 'owner-A', None, expected=self.config.return_value, local_only=False)
        self.assertEqual(result[0]['text'], 'synthetic A')
        self.scope.assert_called_once_with('owner-A', None, 'openai', 'synthetic')

    def test_drift_before_lookup(self):
        self.config.return_value = ('ollama','changed')
        with self.assertRaises(ValueError):
            self.authorize()
        self.scope.assert_not_called()

    def test_missing_owner(self):
        with self.assertRaises(ValueError):
            sec.reauthorize_passages([self.passage], '', None, expected=self.cfg)
        self.scope.assert_not_called()
