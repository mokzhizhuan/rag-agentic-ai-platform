import unittest
from .query_processing import plan_queries


class QueryProcessingTests(unittest.TestCase):
    def test_original_and_normalization(self):
        result = plan_queries('  What  is BLUE-123?  ')
        self.assertEqual(result['queries'], ['What  is BLUE-123?'])
        self.assertEqual(result['rewritten_query'], 'What is BLUE-123?')

    def test_rewrite_preserves_negation(self):
        result = plan_queries('Can you tell me which service is not enabled?')
        self.assertEqual(result['queries'][1], 'which service is not enabled?')

    def test_independent_questions(self):
        result = plan_queries('What is Bluebird? And which database does Bluebird use?')
        self.assertEqual(result['queries'][1:], ['What is Bluebird', 'which database does Bluebird use?'])

    def test_no_unsafe_noun_split(self):
        q = 'Which authentication and database technologies does Bluebird use?'
        self.assertEqual(plan_queries(q)['queries'], [q])

    def test_limit_and_flags(self):
        q = 'Can you tell me what is A? And what is B?'
        self.assertEqual(plan_queries(q, max_queries=1)['queries'], [q])
        self.assertEqual(plan_queries(q, rewrite=False, decompose=False)['queries'], [q])

    def test_assistant_and_deduplication(self):
        result = plan_queries('Find Bluebird', assistant=lambda _: '["find bluebird", "Bluebird database", "Bluebird database"]')
        self.assertEqual(result['queries'], ['Find Bluebird', 'Bluebird database'])
        self.assertEqual(result['assistant_status'], 'accepted')

    def test_malformed_assistant(self):
        for raw in ['{"owner_sub":"other"}', '["valid query", 3]', 'invalid', 'x'*6001]:
            result = plan_queries('Find Bluebird', assistant=lambda _: raw)
            self.assertEqual(result['queries'], ['Find Bluebird'])
            self.assertEqual(result['assistant_status'], 'fallback')

    def test_provider_failure(self):
        def fail(_):
            raise TimeoutError()
        self.assertEqual(plan_queries('Find Bluebird', assistant=fail)['assistant_status'], 'fallback')

    def test_invalid_options(self):
        for q, options in [(None, {}), ('x', {}), ('x'*1001, {}), ('valid', {'max_queries': True}), ('valid', {'max_queries': 6}), ('valid', {'rewrite': 1}), ('valid', {'assistant': 5})]:
            with self.assertRaises(ValueError):
                plan_queries(q, **options)
