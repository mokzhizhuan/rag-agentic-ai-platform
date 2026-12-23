"""Exercise real graph orchestration and workflow boundary with mocked inference."""
from unittest.mock import patch
from django.test import SimpleTestCase
from knowledge.grounding import ABSTENTION, build_registry
from knowledge.compression import compress_passages
from ai_frameworks.benchmarks.langgraph_runner import run_langgraph_benchmark
from ai_frameworks.langflow.rag import answer_with_langflow
from ai_frameworks.langgraph_agent.runner import stream_agent


class GraphFlowGroundingTests(SimpleTestCase):
    def setUp(self):
        self.question = 'Which database does Project Cedar use?'
        self.text = 'Project Cedar uses PostgreSQL as its database.'
        self.passage = dict(document_id=17, filename='synthetic.txt', page=None,
                            chunk_index=0, similarity=.9, text=self.text)
        self.registry = build_registry(compress_passages(self.question, [dict(
            self.passage, chunk_id=31, chunk_metadata={})]))

    def graph(self, question, answer):
        with patch('ai_frameworks.langgraph_agent.nodes.knowledge_search', return_value=[self.passage]) as retrieve, \
             patch('ai_frameworks.evaluation.grounded_capture.registry_for', return_value=self.registry), \
             patch('ai_frameworks.langgraph_agent.nodes.stream_with_chain', return_value=iter([answer])) as stream:
            result = run_langgraph_benchmark(question, 'owner-a', capture_context=True,
                                             document_ids=[17], grounded=True)
            retrieve.assert_called_once_with(question, 'owner-a', document_ids=[17])
            return result, stream

    def test_graph_native_path_and_fallback(self):
        result, stream = self.graph(self.question, 'PostgreSQL.')
        self.assertEqual(result['execution_path'], ['initialize','router','knowledge_search','generate'])
        self.assertEqual(result['answer'], self.text+' [1]')
        self.assertEqual(result['grounding_status'], 'extractive_fallback')
        self.assertEqual(result['retrieved_contexts'], [self.text])
        self.assertTrue(result['generation_performed'])
        self.assertIsNone(result['metrics']['first_token_ms'])
        # Evidence travels as user data, never as system policy.
        self.assertIn(self.text, stream.call_args.kwargs['question'])
        self.assertNotIn(self.text, stream.call_args.kwargs['system_override'])

    def test_graph_model_abstention_recovers_explicit_sentence(self):
        result, stream = self.graph(self.question, ABSTENTION)
        self.assertEqual(result['answer'], self.text+' [1]')
        self.assertEqual(result['grounding_status'], 'extractive_fallback')
        self.assertTrue(result['generation_performed'])
        stream.assert_called_once()

    def test_graph_early_abstention(self):
        result, stream = self.graph('What is the office address?', 'unused')
        self.assertEqual(result['answer'], ABSTENTION)
        self.assertFalse(result['generation_performed'])
        stream.assert_not_called()

    def test_graph_scope_required(self):
        with self.assertRaises(ValueError):
            list(stream_agent(self.question,'owner-a',mode='rag',grounded=True))
        with self.assertRaises(ValueError):
            list(stream_agent(self.question,'owner-a',mode='rag',grounded=True,document_ids=[17],thread_id='test'))

    def flow(self, question, grounded=True):
        with patch('ai_frameworks.langflow.rag.get_langflow_config'), \
             patch('ai_frameworks.langflow.rag.retrieve_passages', return_value=[self.passage]), \
             patch('ai_frameworks.langflow.rag.reauthorize_passages', side_effect=lambda passages, *a, **k: passages), \
             patch('ai_frameworks.evaluation.grounded_capture.registry_for', return_value=self.registry), \
             patch('ai_frameworks.langflow.rag.run_langflow_rag',return_value={'answer':'PostgreSQL. [1]'}) as run:
            result = answer_with_langflow(question,'owner-a',capture_context=True,document_ids=[17],grounded=grounded)
            return result,run

    def test_flow_early_abstention(self):
        result,run = self.flow('What is the office address?')
        self.assertEqual(result['answer'],ABSTENTION)
        self.assertFalse(result['generation_performed'])
        self.assertEqual(result['retrieved_contexts'],[self.text])
        self.assertEqual(result['metrics']['supplied_chunks'],0)
        run.assert_not_called()

    def test_flow_native_generation(self):
        result,run = self.flow(self.question)
        self.assertEqual(result['answer'],'PostgreSQL. [1]')
        self.assertEqual(result['grounding_status'],'workflow_output_unverified')
        self.assertTrue(result['generation_performed'])
        run.assert_called_once()

    def test_flow_legacy_unchanged(self):
        result,run = self.flow('What is the office address?',grounded=False)
        self.assertNotIn('grounding_status',result)
        run.assert_called_once()

    def test_flow_scope_required(self):
        with self.assertRaises(ValueError):
            answer_with_langflow(self.question,'owner-a',grounded=True)


    def test_graph_flattened_ingestion_fixture_recovers(self):
        self.question = 'Which authentication service does Project Cedar use?'
        self.text = ('Project Cedar is a synthetic integration testing project. '
                     'Authentication Service: Keycloak Database: PostgreSQL Equipment Unit Price: SGD 125')
        self.passage['text'] = self.text
        self.registry = build_registry(compress_passages(self.question, [dict(
            self.passage, chunk_id=31, chunk_metadata={})]))
        result, stream = self.graph(self.question, ABSTENTION)
        self.assertIn('Authentication Service: Keycloak', result['answer'])
        self.assertEqual(result['grounding_status'], 'extractive_fallback')
        self.assertTrue(result['generation_performed'])
        stream.assert_called_once()
