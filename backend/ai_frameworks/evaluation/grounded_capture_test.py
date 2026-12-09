"""Provider-free regression tests for the internal grounded profile."""
from unittest import TestCase
from unittest.mock import Mock
from .grounded_capture import generate, profiles, GROUNDED_PROFILE, STANDARD_PROFILE, GRAPH_PROFILE, FLOW_PROFILE
from knowledge.grounding import ABSTENTION, build_registry
from knowledge.compression import compress_passages


class GroundedCaptureTests(TestCase):
    def setUp(self):
        self.question = 'Which database does Project Bluebird use?'
        self.sentence = 'Project Bluebird uses PostgreSQL as its database.'
        self.registry = build_registry(compress_passages(self.question, [dict(chunk_id=1,
            document_id=15, filename='synthetic.txt', page=None, chunk_index=0,
            text=self.sentence, chunk_metadata={})]))

    def test_framework_dispatch_and_literal_citation(self):
        for engine in ('custom','langchain','llamaindex'):
            stream = Mock(return_value=iter([self.sentence + ' [1]']))
            self.assertEqual(generate(self.question,self.registry,engine,stream),
                (self.sentence+' [1]',True,'literal_match'))
            args = stream.call_args.kwargs
            self.assertEqual(args['engine'],engine)
            self.assertEqual(args['passages'],[])
            self.assertIn(self.sentence,args['system_override'])

    def test_missing_citation_fallback(self):
        stream = Mock(return_value=iter(['PostgreSQL.']))
        self.assertEqual(generate(self.question,self.registry,'custom',stream),
            (self.sentence+' [1]',True,'extractive_fallback'))

    def test_insufficient_evidence_no_model_call(self):
        stream = Mock()
        self.assertEqual(generate('What is the office address?',self.registry,'custom',stream),
            (ABSTENTION,False,'insufficient_evidence'))
        stream.assert_not_called()

    def test_model_abstention_preserved(self):
        stream = Mock(return_value=iter([ABSTENTION]))
        self.assertEqual(generate(self.question,self.registry,'custom',stream),
            (ABSTENTION,True,'model_abstained'))

    def test_profile_identity_and_unsupported_dispatch(self):
        self.assertEqual(profiles(['custom','langgraph','langflow']),
            {'custom':GROUNDED_PROFILE,'langgraph':GRAPH_PROFILE,'langflow':FLOW_PROFILE})
        with self.assertRaises(ValueError):
            generate(self.question,self.registry,'langgraph',Mock())
