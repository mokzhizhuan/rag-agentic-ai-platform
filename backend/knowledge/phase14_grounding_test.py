from unittest import TestCase
from .chat_grounding import evidence_sufficient, fallback_excerpts, checked_answer
from .grounding import ABSTENTION, validate_grounded_answer


class Phase14GroundingTests(TestCase):
    def setUp(self):
        self.excerpts = ['Project Atlas contains fictional test data.',
                         'Project Atlas uses Keycloak.',
                         'Project Atlas uses PostgreSQL as its database.',
                         'Project Atlas uses a local model.',
                         'Project Atlas uses a backend API.',
                         'The pgvector extension stores embedding vectors.',
                         "Project Atlas's fictional verification code is ATLAS-7429."]
        self.row = {'citation_id': 2, 'excerpts': self.excerpts}
        self.question = "What is Project Atlas's fictional verification code?"

    def test_plural_and_multi_attribute(self):
        q = 'Which database and vector extension does Project Atlas use?'
        self.assertTrue(evidence_sufficient(q, [self.row]))
        answer = fallback_excerpts(q, [self.row])
        self.assertIn('PostgreSQL', answer)
        self.assertIn('pgvector', answer)
        self.assertEqual(validate_grounded_answer(answer, [self.row])['status'], 'literal_match')

    def test_late_excerpt(self):
        self.assertEqual(fallback_excerpts(self.question, [self.row]), self.excerpts[-1] + ' [2]')

    def test_second_citation(self):
        first = {'citation_id': 1, 'excerpts': ['The verification identifier is CEDAR-TEST.']}
        self.assertEqual(fallback_excerpts(self.question, [first, self.row]), self.excerpts[-1] + ' [2]')

    def test_no_cross_citation_coverage(self):
        rows = [{'citation_id': 1, 'excerpts': ['Project Atlas is fictional.']},
                {'citation_id': 2, 'excerpts': ['The verification code is ABC.']}]
        self.assertEqual(fallback_excerpts(self.question, rows), ABSTENTION)

    def test_ambiguous_candidates(self):
        other = {'citation_id': 3, 'excerpts': ["Project Atlas's fictional verification code is DIFFERENT."]}
        self.assertEqual(fallback_excerpts(self.question, [self.row, other]), ABSTENTION)

    def test_missing_attribute(self):
        q = 'What is Project Atlas cloud hosting region?'
        self.assertFalse(evidence_sufficient(q, [self.row]))
        self.assertEqual(fallback_excerpts(q, [self.row]), ABSTENTION)

    def test_invalid_generated_citation(self):
        self.assertEqual(checked_answer([self.excerpts[-1] + ' [99]'], [self.row])[0], ABSTENTION)

    def test_no_arbitrary_identifier_stemming(self):
        self.assertFalse(evidence_sufficient('Atlas?', [{'citation_id': 1, 'excerpts': ['Atla']}]))
