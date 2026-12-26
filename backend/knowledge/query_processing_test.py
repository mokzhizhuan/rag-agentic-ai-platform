import json
import unittest
from .query_processing import plan_queries, same_conditions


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


class SameConditionTests(unittest.TestCase):
    def test_a_plausible_wording_that_changes_a_condition_is_rejected(self):
        for original, variant in (("Which rooms are not open on Sunday?", "Which rooms are open on Sunday?"),
                                  ("What does the HP-200 cost?", "What does the HP-210 cost?"),
                                  ("What did a ticket cost in 2023?", "What does a ticket cost?"),
                                  ("Can I cancel 3 days before arrival?", "Can I cancel 3 weeks before arrival?"),
                                  ("Which parcels over 20 kg are accepted?", "Which parcels over 20 g are accepted?"),
                                  ("What may visitors bring before 10 am?", "What may visitors bring after 10 am?"),
                                  ('Where is the "Blue Heron" kept?', "Where is the boat kept?"),
                                  ("Who trained Marta Keller?", "Who trained Paula Keller?"),
                                  ("哪些房间星期天不开放？", "哪些房间星期天开放？"), ("5人以上的团体有优惠吗？", "5人以下的团体有优惠吗？"),
                                  ("日曜日に開いていない部屋はどこですか？", "日曜日に開いている部屋はどこですか？"), ("20歳未満は入れますか？", "20歳以上は入れますか？"),
                                  ("일요일에 열지 않는 방은 어디인가요?", "일요일에 여는 방은 어디인가요?"), ("3일 이전에 취소하면 되나요?", "3일 이후에 취소하면 되나요?")):
            self.assertFalse(same_conditions(original, variant), variant)
            self.assertNotIn(variant, plan_queries(original, assistant=lambda _: json.dumps([variant]), rewrite=False, decompose=False)["queries"])

    def test_other_words_for_the_same_question_are_kept(self):
        for original, variant in (("What does the HP-200 cost?", "What is the price of the HP-200?"), ("Who fixes the lift?", "Who repairs the elevator?"),
                                  ("电梯坏了找谁？", "电梯由谁维修？"), ("荷物はどこに置けますか？", "荷物の置き場はどこですか？"), ("표는 어디서 사나요?", "입장권은 어디에서 파나요?")):
            self.assertTrue(same_conditions(original, variant), variant)
