import unittest
from .chat_grounding import validate_chat_profile, evidence_sufficient, checked_answer, fallback_excerpts
from .grounding import ABSTENTION

REGISTRY = [{'citation_id': 1, 'excerpts': ['Project Atlas uses PostgreSQL.', 'The authentication service is Keycloak.']}]


class ChatGroundingTests(unittest.TestCase):
    def test_modes(self):
        for engine in ('custom', 'langchain', 'llamaindex'):
            for profile in ('advanced', 'deep'):
                validate_chat_profile(profile, 'rag', engine, 'ollama', False, 'Atlas?')
        validate_chat_profile('standard', 'agent', 'langgraph', 'openai', True, 'x')

    def test_invalid(self):
        for mode, engine, provider, files in [('auto','custom','ollama',False), ('rag','langgraph','ollama',False), ('rag','langflow','ollama',False), ('rag','custom','openai',False), ('rag','custom','ollama',True)]:
            with self.assertRaises(ValueError):
                validate_chat_profile('deep',mode,engine,provider,files,'Atlas?')
        with self.assertRaises(ValueError):
            validate_chat_profile('unknown','rag','custom','ollama',False,'Atlas?')

    def test_sufficiency(self):
        self.assertTrue(evidence_sufficient('Which authentication service does Project Atlas use?', REGISTRY))
        self.assertFalse(evidence_sufficient("What is Project Atlas's cloud hosting region?", REGISTRY))
        self.assertFalse(evidence_sufficient('Atlas?', []))
        self.assertFalse(evidence_sufficient('What?', REGISTRY))

    def test_publication(self):
        answer = 'The authentication service is Keycloak. [1]'
        self.assertEqual(checked_answer(iter([answer[:10],answer[10:]]), REGISTRY), (answer,'literal_match'))
        for bad in ('The authentication service is Auth0. [1]', 'The authentication service is Keycloak. [99]', answer+'\nOther claim. [1]', ''):
            self.assertEqual(checked_answer(iter([bad]), REGISTRY)[0], ABSTENTION)
        self.assertEqual(checked_answer(iter([ABSTENTION]), REGISTRY), (ABSTENTION,'abstained'))

    def test_generation_failure_and_bound(self):
        def broken():
            yield 'The authentication service is Keycloak. [1]'
            raise RuntimeError('failure')
        with self.assertRaises(RuntimeError): checked_answer(broken(), REGISTRY)
        with self.assertRaises(ValueError): checked_answer(iter(['x'*16001]), REGISTRY)
        with self.assertRaises(ValueError): checked_answer(iter([None]), REGISTRY)

    def test_fallback_atlas(self):
        registry = [{'citation_id': 1, 'excerpts': ['Project Atlas — Equipment Inventory Project Atlas uses PostgreSQL as its database.', 'The authentication service is Keycloak.', 'Each equipment unit costs 120 Singapore dollars.']}]
        for q in ('Which authentication service does Project Atlas use?', 'Which database does Project Atlas use? Which authentication service does Project Atlas use?'):
            answer = fallback_excerpts(q, registry)
            self.assertIn('The authentication service is Keycloak. [1]', answer)
            self.assertIn('PostgreSQL as its database. [1]', answer)
            self.assertNotIn('120 Singapore dollars', answer)
            from .grounding import validate_grounded_answer
            self.assertEqual(validate_grounded_answer(answer, registry)['status'], 'literal_match')

    def test_fallback_no_cross_document_coverage(self):
        registry = [{'citation_id': 1, 'excerpts': ['Project Atlas uses PostgreSQL.']}, {'citation_id': 2, 'excerpts': ['The authentication service is Keycloak.']}]
        self.assertEqual(fallback_excerpts('Which authentication service does Project Atlas use?', registry), ABSTENTION)
        self.assertEqual(fallback_excerpts('What is the cloud hosting region for Project Atlas?', REGISTRY), ABSTENTION)
        self.assertEqual(fallback_excerpts('Atlas?', []), ABSTENTION)

    def test_fallback_rejects_unpublishable_excerpt(self):
        registry = [{'citation_id': 1, 'excerpts': ['Project Atlas uses [unverified] authentication.']}]
        self.assertEqual(fallback_excerpts('Which authentication does Project Atlas use?', registry), ABSTENTION)
