"""Real Django routing, JSON rendering and read-only diagnostics regressions."""
import json
import os
from io import StringIO, BytesIO
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase, override_settings
from django.core.management import call_command
from django.urls import resolve
from rest_framework.test import APIClient
from core.authentication import TokenUser
from core.integration import ENGINES
from core.integration_views import database_probe, snapshot
from ai_frameworks.observability.privacy import ALLOWED_ENGINES
from ai_frameworks.engine import SUPPORTED_ENGINES
from ai_frameworks.benchmarks.runner import BENCHMARK_ENGINES
from ai_frameworks.langflow.rag_views import run_rag_workflow
from core.test_people import ADMIN, people, signed_in

READINESS = '/api/diagnostics/system-readiness/'
STREAM = '/api/chat/ask-stream/'


@people(database=False)
class SystemIntegrationApiTests(SimpleTestCase):
    def setUp(self):
        self.client=APIClient();self.client.force_authenticate(user=signed_in('system-owner-a', ADMIN))

    def advanced(self, **fields):
        data={'question':'Calculate 25 * 12.','engine':'langgraph','mode':'advanced','provider':'ollama',**fields}
        return self.client.post(STREAM,data,format='json',HTTP_ACCEPT='text/event-stream')

    @patch('core.integration_views.snapshot')
    def test_readiness_authentication_method_and_parameters(self, snap):
        anonymous=APIClient()
        self.assertIn(anonymous.get(READINESS).status_code,(401,403))
        self.assertEqual(self.client.post(READINESS,{},format='json').status_code,403)
        self.assertEqual(self.client.get(READINESS,{'url':'http://example.invalid'}).status_code,400)
        self.client.force_authenticate(user=TokenUser({'sub':' invalid '}))
        self.assertEqual(self.client.get(READINESS).status_code,403)
        snap.assert_not_called()

    @patch('core.integration_views.snapshot',return_value={'schema':'system-readiness-v1','framework_routes':list(ENGINES),'checks':[]})
    def test_readiness_no_store_authenticated_get(self,snap):
        response=self.client.get(READINESS)
        self.assertEqual(response.status_code,200);self.assertEqual(response['Cache-Control'],'no-store')
        self.assertEqual(response.json()['schema'],'system-readiness-v1');snap.assert_called_once_with(authenticated=True)

    @override_settings(KEYCLOAK_JWKS_URL='http://keycloak:8080/realms/rag-app/protocol/openid-connect/certs')
    @patch('core.integration_views.database_probe',return_value={'component':'postgresql','status':'verified','note':'SQL query succeeded.'})
    @patch('core.integration_views.requests.Session')
    @patch('config.secret_manager.is_openai_configured',return_value=True)
    @patch('ai_frameworks.langflow.config.get_langflow_config')
    def test_snapshot_separates_configuration_and_connectivity(self,langflow,openai,session,db):
        fake=session.return_value.__enter__.return_value
        fake.get.return_value.__enter__.return_value.status_code=200
        with patch.dict(os.environ,{'LANGFLOW_ENABLED':'true','LANGFLOW_RAG_API_ENABLED':'true','LANGFLOW_BASE_URL':'http://langflow:7860','OLLAMA_BASE_URL':'http://host.docker.internal:11434','RAG_AGENT_TOOL_TRANSPORT':'mcp','EMBEDDING_PROVIDER':'ollama','OLLAMA_EMBED_MODEL':'synthetic-private-model'}):
            result=snapshot(authenticated=True)
        checks={c['component']:c for c in result['checks']}
        self.assertEqual(checks['keycloak_session']['status'],'verified');self.assertEqual(checks['ollama']['status'],'reachable')
        self.assertEqual(checks['agent_transport']['status'],'configured');self.assertEqual(checks['langflow_rag']['status'],'configured')
        self.assertEqual(checks['agent_worker']['status'],'not_checked');self.assertEqual(checks['generation_worker']['status'],'not_checked')
        self.assertEqual(checks['mcp_execution']['status'],'not_checked');self.assertEqual(checks['openai']['status'],'configured')
        self.assertFalse(fake.trust_env);self.assertEqual(fake.get.call_count,3)
        self.assertNotIn('synthetic-private-model',repr(result));self.assertNotIn('host.docker.internal',repr(result))
        langflow.assert_called_once_with(rag=True)

    def test_five_framework_registry_and_separate_langflow_endpoint(self):
        from ai_frameworks.capabilities import CHAT_ONLY_ENGINES
        self.assertEqual(tuple(SUPPORTED_ENGINES),(*ENGINES[:-1],*CHAT_ONLY_ENGINES))
        self.assertEqual(tuple(BENCHMARK_ENGINES),ENGINES)
        self.assertEqual({*ENGINES,*CHAT_ONLY_ENGINES},ALLOWED_ENGINES)
        self.assertEqual(resolve('/api/langflow/rag/').func,run_rag_workflow)
        self.assertEqual(self.advanced(engine='langflow',mode='rag').status_code,400)

    def test_rendered_advanced_credential_error_json(self):
        secret='sk-proj-'+'x'*40
        response=self.advanced(question='Explain '+secret)
        self.assertEqual(response.status_code,400);self.assertEqual(response['Content-Type'],'application/json')
        self.assertEqual(response.json(),{'detail':'Invalid advanced agent objective.'})
        self.assertNotIn(secret,response.content.decode())

    def test_rendered_stream_authentication_error_json(self):
        response=APIClient().post(STREAM,{'question':'Calculate 1+1'},format='json',HTTP_ACCEPT='text/event-stream')
        self.assertIn(response.status_code,(401,403));self.assertEqual(response['Content-Type'],'application/json')
        self.assertIn('detail',response.json())

    def test_non_object_stream_body_rejected_json(self):
        response=self.client.post(STREAM,['question'],format='json',HTTP_ACCEPT='text/event-stream')
        self.assertEqual(response.status_code,400);self.assertEqual(response.json(),{'detail':'Invalid request body.'})

    def test_advanced_and_llamaindex_provider_restrictions(self):
        self.assertEqual(self.advanced(engine='custom').json()['detail'],'Advanced agent requires LangGraph and local Ollama.')
        with patch('chat.views.is_openai_configured',return_value=True):
            response=self.advanced(provider='openai');self.assertEqual(response.status_code,400)
            response=self.advanced(engine='llamaindex',mode='rag',provider='openai')
            self.assertEqual(response.json()['detail'],'LlamaIndex currently supports Ollama only.')

    def test_worker_observation_cli_no_raw_arguments(self):
        out=StringIO()
        with patch('pathlib.Path.open',return_value=BytesIO(b'python\0-u\0manage.py\0agent_worker\0')):
            call_command('system_integration_check',worker='agent_worker',stdout=out)
        self.assertTrue(json.loads(out.getvalue())['process_observed']);self.assertNotIn('manage.py',out.getvalue())


class SystemDatabaseReadinessTests(TestCase):
    def test_actual_postgresql_vector_query(self):
        result=database_probe()
        self.assertEqual(result['status'],'verified');self.assertGreaterEqual(result['elapsed_ms'],0)

    @patch('core.integration_views.connection.cursor',side_effect=RuntimeError('private db password'))
    def test_database_exception_redacted(self,cursor):
        result=database_probe();self.assertEqual(result['status'],'unavailable');self.assertNotIn('private',repr(result))
