import json
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient
from core.authentication import TokenUser
from knowledge.models import KnowledgeDocument, KnowledgeChunk
from knowledge.grounding import ABSTENTION
from chat.document_names import names_document
from chat.models import ChatMessage


class GroundedChatIntegrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=TokenUser({'sub':'grounded-a'}))
        for owner, text in [('grounded-a','Project Atlas uses PostgreSQL. The authentication service is Keycloak.'), ('grounded-b','Project Atlas uses PRIVATE-B. The authentication service is PRIVATE-B.')]:
            doc = KnowledgeDocument.objects.create(owner_sub=owner,filename=owner+'.txt',byte_size=100,status='ready',embedding_provider='ollama',embedding_model='test')
            KnowledgeChunk.objects.create(document=doc,index=0,text=text,embedding=[1.,0.,0.])
        for target,value in [('knowledge.embeddings.config',('ollama','test')),('knowledge.hybrid.config',('ollama','test')),('knowledge.hybrid.embed',[[1.,0.,0.]]),('chat.views.chat_settings',('ollama','test-model'))]:
            p=patch(target,return_value=value); p.start(); self.addCleanup(p.stop)
        p=patch('chat.views.record'); p.start(); self.addCleanup(p.stop)

    def post(self, **options):
        data = dict(question='Which authentication service does Project Atlas use?', mode='rag', engine='custom', provider='ollama', retrieval_profile='advanced')
        return self.client.post('/api/chat/ask-stream/', {**data, **options}, format='json')

    def events(self, response):
        self.assertEqual(response.status_code,200)
        body=b''.join(response.streaming_content).decode()
        self.assertNotIn('PRIVATE-B',body)
        return [(frame.splitlines()[0][7:],json.loads(frame.splitlines()[1][6:])) for frame in body.strip().split('\n\n')]

    def test_engines_and_sources(self):
        for engine in ('custom','langchain','llamaindex'):
            for profile in ('advanced','deep'):
                answer='The authentication service is Keycloak. [1]'
                with patch('chat.views.stream_with_engine',return_value=iter([answer])) as generation:
                    # closing() expects a generator with close(), as the actual dispatcher provides.
                    generation.return_value=(part for part in [answer])
                    events=self.events(self.post(engine=engine,retrieval_profile=profile))
                self.assertEqual([p['text'] for k,p in events if k=='token'],[answer])
                sources=next(p['sources'] for k,p in events if k=='sources')
                self.assertEqual([s['citation_id'] for s in sources],[1])
                self.assertEqual(sources[0]['retrieval_profile'],profile)
                self.assertEqual(generation.call_args.kwargs['engine'],engine)
                self.assertNotIn('PRIVATE-B',generation.call_args.args[0])
                self.assertEqual(events[-1][0],'done')
                self.assertEqual(events[-1][1]['assistant_message']['content'],answer)

    def test_insufficient_skips_generation(self):
        with patch('chat.views.stream_with_engine') as generation:
            events=self.events(self.post(question="What is Project Atlas's cloud hosting region?"))
        generation.assert_not_called()
        self.assertEqual([p['text'] for k,p in events if k=='token'],[ABSTENTION])
        self.assertEqual(events[-1][0],'done')

    def test_unsupported_never_published(self):
        bad='The authentication service is Auth0. [1]'
        with patch('chat.views.stream_with_engine',return_value=(x for x in [bad])):
            events=self.events(self.post())
        self.assertEqual([p['text'] for k,p in events if k=='token'],['Project Atlas uses PostgreSQL. [1]\nThe authentication service is Keycloak. [1]'])
        self.assertFalse(ChatMessage.objects.filter(content=bad).exists())
        self.assertEqual(events[-1][0],'done')

    def test_incompatible_and_unauthorized(self):
        with patch('knowledge.chat_grounding.prepare_chat') as retrieve:
            for options in ({'mode':'auto'}, {'engine':'langgraph'}, {'provider':'openai'}, {'retrieval_profile':'bad'}, {'owner_sub':'grounded-b'}):
                self.assertEqual(self.post(**options).status_code,400)
            self.client.force_authenticate(user=None)
            self.assertIn(self.post().status_code,(401,403))
        retrieve.assert_not_called()

    def test_invalid_citation_and_partial_never_published(self):
        for bad in ('The authentication service is Keycloak. [99]', 'The authentication service is Keycloak. [1]\nUnsupported claim. [1]'):
            with patch('chat.views.stream_with_engine',return_value=(x for x in [bad])):
                events=self.events(self.post())
            self.assertEqual([p['text'] for k,p in events if k=='token'],['Project Atlas uses PostgreSQL. [1]\nThe authentication service is Keycloak. [1]'])
            self.assertFalse(ChatMessage.objects.filter(content=bad).exists())

    def test_generation_error_does_not_save_partial_answer(self):
        def failing():
            yield 'The authentication service is Keycloak. [1]'
            from chat.providers import ChatProviderError
            raise ChatProviderError('Synthetic generation failure.')
        with patch('chat.views.stream_with_engine',return_value=failing()):
            events=self.events(self.post())
        self.assertFalse(any(k=='token' or k=='done' for k,p in events))
        self.assertEqual(events[-1][0],'error')
        self.assertEqual(ChatMessage.objects.count(),0)

    def test_paraphrase_fallback_labeled_and_scoped(self):
        bad = 'Project Atlas uses Keycloak for authentication. [1]'
        with patch('chat.views.stream_with_engine', return_value=(x for x in [bad])):
            events = self.events(self.post())
        answer = events[-1][1]['assistant_message']
        self.assertEqual(answer['model'], 'retrieved excerpts (not a verified answer)')
        self.assertIn('The authentication service is Keycloak. [1]', answer['content'])
        self.assertNotIn(bad, answer['content'])
        self.assertEqual([s['citation_id'] for s in answer['sources']], [1])


class NamedDocumentTests(SimpleTestCase):
    files = ['RAG Benchmarking Progress.pdf', 'Project Bluebird Technical Documentation.md', 'notes.txt', '年假政策手册.docx']

    def test_named(self):
        for question in ('What does the RAG benchmarking document say about multilingual questions?',
                         'Summarise the RAG benchmark PDF', 'What is in rag_benchmarking_progress.pdf?',
                         'Explain project bluebird technical documentation', 'What does the Bluebird document cover?',
                         'What is in notes.txt?', '年假政策手册里写了什么？'):
            self.assertTrue(names_document(question, self.files), question)

    def test_general_questions_are_not_claimed(self):
        for question in ('What is RAG?', 'How do I take good notes?', 'What is the purpose of a Word document?',
                         'How do I open the config file in Linux?', 'What is the best PDF reader?',
                         'Tell me about the project', 'How do I write technical documentation?', ''):
            self.assertFalse(names_document(question, self.files), question)
        self.assertFalse(names_document('What does the RAG benchmarking document say?', []))


class AutoRoutingTests(TestCase):
    question = 'What does the Atlas handbook document say about authentication?'
    setUp = GroundedChatIntegrationTests.setUp
    post = GroundedChatIntegrationTests.post
    events = GroundedChatIntegrationTests.events

    def ask(self, **options):
        with patch('chat.views.config', return_value=('ollama', 'test')), \
                patch('chat.views.embed', return_value=[[1., 0., 0.]]), \
                patch('chat.views.plan_auto', return_value='general') as planner, \
                patch('chat.views.stream_with_engine', return_value=(x for x in ['Keycloak. [1]'])):
            events = self.events(self.post(question=self.question, mode='auto', retrieval_profile='standard', **options))
        return planner, next(p['name'] for k, p in events if k == 'tool'), events

    def test_naming_an_own_document_searches_it(self):
        KnowledgeDocument.objects.filter(owner_sub='grounded-a').update(filename='Atlas Handbook.txt')
        planner, tool, events = self.ask()
        planner.assert_not_called()
        self.assertEqual(tool, 'knowledge_search')
        self.assertEqual(len(next(p['sources'] for k, p in events if k == 'sources')), 1)

    def test_other_peoples_and_failed_documents_do_not_count(self):
        KnowledgeDocument.objects.filter(owner_sub='grounded-b').update(filename='Atlas Handbook.txt')
        KnowledgeDocument.objects.create(owner_sub='grounded-a', filename='Atlas Handbook.txt', byte_size=1, status='failed')
        planner, tool, _ = self.ask()
        planner.assert_called_once()
        self.assertEqual(tool, 'general')

    def test_langgraph_is_told_to_search(self):
        for filename, expected in (('Atlas Handbook.txt', True), ('other.txt', False)):
            KnowledgeDocument.objects.filter(owner_sub='grounded-a').update(filename=filename)
            events = [{'type': 'graph_answer', 'payload': {'answer': 'Keycloak.'}}]
            with patch('chat.views.stream_graph_events', return_value=iter(events)) as graph:
                self.events(self.post(question=self.question, mode='auto', engine='langgraph', retrieval_profile='standard'))
            self.assertIs(graph.call_args.kwargs['force_knowledge'], expected)


class CombinedSearchTests(TestCase):
    """Standard answers rank passages by meaning and by exact words."""
    setUp = GroundedChatIntegrationTests.setUp
    post = GroundedChatIntegrationTests.post
    events = GroundedChatIntegrationTests.events

    def library(self):
        doc = KnowledgeDocument.objects.create(owner_sub='grounded-a', filename='tools.txt', byte_size=1, status='ready',
                                               embedding_provider='ollama', embedding_model='test')
        for index, text in enumerate(['Clustering overview.', 'Grouping notes.', 'More grouping notes.']):
            KnowledgeChunk.objects.create(document=doc, index=index, text=text, embedding=[1., .01*index, 0.])
        # Further away in meaning, but it is the only passage with the exact name.
        KnowledgeChunk.objects.create(document=doc, index=9, text='DBSCAN finds noise and duplicates.', embedding=[.6, .8, 0.])
        # Exact name, but below the similarity threshold.
        KnowledgeChunk.objects.create(document=doc, index=10, text='DBSCAN appears in an unrelated list.', embedding=[0., 0., 1.])

    def sources(self, question='What does DBSCAN find?', **options):
        with patch.dict('os.environ', RAG_TOP_K='2', RAG_MIN_SIMILARITY='0.15'), \
                patch('chat.views.config', return_value=('ollama', 'test')), \
                patch('chat.views.embed', return_value=[[1., 0., 0.]]) as embed, \
                patch('chat.views.stream_with_engine', return_value=(x for x in ['Noise. [1]'])):
            events = self.events(self.post(question=question, retrieval_profile='standard', **options))
        embed.assert_called_once()
        self.assertEqual(events[-1][0], 'done')
        return next(p['sources'] for k, p in events if k == 'sources')

    def test_exact_name_is_found(self):
        self.library()
        for engine in ('custom', 'haystack'):
            sources = self.sources(engine=engine)
            self.assertEqual(len(sources), 2)
            match = next(s for s in sources if 'DBSCAN' in s['excerpt'])
            self.assertEqual((match['chunk_index'], match['similarity']), (9, .6))

    def test_meaning_still_works_without_shared_words(self):
        self.library()
        self.assertEqual([s['excerpt'] for s in self.sources('zzz qqq')][0],
                         'Project Atlas uses PostgreSQL. The authentication service is Keycloak.')

    def test_long_question(self):
        self.library()
        self.assertTrue(any('DBSCAN' in s['excerpt'] for s in self.sources('What does DBSCAN find? ' + 'please ' * 200)))
