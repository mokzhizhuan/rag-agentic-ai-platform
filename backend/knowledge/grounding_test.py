from copy import deepcopy
from unittest import TestCase
from .compression import compress_passages
from .grounding import (ABSTENTION, build_registry, build_grounded_prompt,
                        validate_grounded_answer)


class GroundingTests(TestCase):
    def setUp(self):
        self.row = {'chunk_id': 1, 'document_id': 2, 'filename': 'test.xlsx', 'page': None,
                    'chunk_index': 0, 'text': 'Bluebird uses Keycloak. It does not use Auth0.',
                    'chunk_metadata': {'source': {'worksheet': 'Infrastructure', 'row': 2}}}
        self.compression = compress_passages('Bluebird', [self.row])
        self.registry = build_registry(self.compression)

    def test_registry(self):
        self.assertEqual(self.registry[0]['citation_id'], 1)
        self.assertEqual(self.registry[0]['chunk_metadata'], self.row['chunk_metadata'])
        self.assertEqual(self.registry[0]['text'], self.row['text'])
        self.registry[0]['chunk_metadata']['source']['row'] = 3
        self.assertEqual(self.compression['original_passages'][0]['chunk_metadata']['source']['row'], 2)

    def test_tampered_excerpt(self):
        bad = deepcopy(self.compression)
        bad['passages'][0]['compressed_text'] = 'Invented.'
        with self.assertRaises(ValueError): build_registry(bad)

    def test_tampered_identity(self):
        bad = deepcopy(self.compression)
        bad['passages'][0]['document_id'] = 99
        with self.assertRaises(ValueError): build_registry(bad)

    def test_invalid_spans(self):
        bad = deepcopy(self.compression)
        bad['passages'][0]['source_spans'][0]['start'] = -1
        with self.assertRaises(ValueError): build_registry(bad)

    def test_literal_support(self):
        self.assertEqual(validate_grounded_answer('Bluebird uses Keycloak. [1]', self.registry)['status'], 'literal_match')
        self.assertEqual(validate_grounded_answer('It does not use Auth0. [1]', self.registry)['status'], 'literal_match')
        self.assertEqual(validate_grounded_answer('It does use Auth0. [1]', self.registry)['status'], 'unverified')
        self.assertEqual(validate_grounded_answer('use Auth0. [1]', self.registry)['status'], 'unverified')

    def test_missing_and_invalid(self):
        result = validate_grounded_answer('Bluebird uses Keycloak. [9]', self.registry)
        self.assertEqual(result['invalid_citations'], [9])
        for answer in ('Bluebird uses Keycloak.', 'Bluebird uses Keycloak. [01]', 'Bluebird uses Keycloak. [1] [9]'):
            self.assertEqual(validate_grounded_answer(answer, self.registry)['status'], 'unverified')

    def test_partial_and_abstention(self):
        self.assertEqual(validate_grounded_answer('Bluebird uses Keycloak. [1]\nInvented. [1]', self.registry)['status'], 'partial')
        self.assertEqual(validate_grounded_answer(ABSTENTION, [])['status'], 'abstained')
        self.assertEqual(validate_grounded_answer('', [])['status'], 'unverified')

    def test_omitted_evidence(self):
        compression = compress_passages('Bluebird', [self.row], max_chars=2)
        registry = build_registry(compression)
        self.assertEqual(registry, [])
        self.assertNotIn('Keycloak', build_grounded_prompt('Bluebird', registry))
