"""Dependency-free readiness contract and security tests."""
from unittest import TestCase
from unittest.mock import Mock, MagicMock
from .integration import local_probe_url, probe, worker_process_observed, ENGINES


class IntegrationContractTests(TestCase):
    def test_keycloak_endpoint(self):
        url = 'http://keycloak:8080/realms/rag-app/protocol/openid-connect/certs'
        self.assertEqual(local_probe_url('keycloak',url),url)
        self.assertIsNone(local_probe_url('keycloak','http://keycloak:8080/realms/rag-app'))

    def test_ollama_endpoint(self):
        for host in ('host.docker.internal','ollama','localhost','127.0.0.1'):
            self.assertEqual(local_probe_url('ollama',f'http://{host}:11434/'),f'http://{host}:11434/api/tags')

    def test_langflow_endpoint(self):
        self.assertEqual(local_probe_url('langflow','http://langflow:7860'),'http://langflow:7860/health')

    def test_reject_nonlocal_credentials_paths_and_redirect_parameters(self):
        for value in ('https://example.invalid:11434','http://evil.invalid:11434','http://host.docker.internal:11434@evil.invalid:11434',
                      'http://username:password@host.docker.internal:11434','http://host.docker.internal:11434/private',
                      'http://host.docker.internal:11434?target=secret','http://host.docker.internal:11434#secret',
                      'http://host.docker.internal:11435','http://host.docker.internal:bad','http://host.docker.internal:11434\n','\x00http://host.docker.internal:11434','http://host.docker.internal:11434\\private',None,[],'http://[bad'):
            with self.subTest(value=value): self.assertIsNone(local_probe_url('ollama',value))

    def test_unknown_component_never_probes(self):
        getter=Mock()
        self.assertEqual(probe('unknown','http://host.docker.internal:11434',getter)['status'],'not_checked')
        getter.assert_not_called()

    def test_unsupported_url_not_disclosed(self):
        getter=Mock()
        result=probe('ollama','http://secret.example.invalid:11434',getter)
        self.assertEqual(result['status'],'not_checked');self.assertNotIn('secret',str(result));getter.assert_not_called()

    def test_success_only_connectivity_no_body_read(self):
        getter=MagicMock(); response=getter.return_value.__enter__.return_value;response.status_code=200
        result=probe('ollama','http://host.docker.internal:11434',getter)
        self.assertEqual(result['status'],'reachable');self.assertGreaterEqual(result['elapsed_ms'],0)
        getter.assert_called_once_with('http://host.docker.internal:11434/api/tags',timeout=(2,2),allow_redirects=False,stream=True)
        response.json.assert_not_called();response.iter_content.assert_not_called();getter.return_value.__exit__.assert_called_once()

    def test_redirect_and_http_error_not_reachable(self):
        for status in (204,301,302,401,403,404,503):
            getter=MagicMock();getter.return_value.__enter__.return_value.status_code=status
            self.assertEqual(probe('langflow','http://langflow:7860',getter)['status'],'unavailable')

    def test_exception_redacted(self):
        getter=Mock(side_effect=RuntimeError('private credential and internal address'))
        result=probe('ollama','http://host.docker.internal:11434',getter)
        self.assertEqual(result['status'],'unavailable');self.assertNotIn('private',str(result))

    def test_worker_pid1_exact_command(self):
        self.assertTrue(worker_process_observed('agent_worker',b'/usr/local/bin/python\0-u\0manage.py\0agent_worker\0'))
        self.assertTrue(worker_process_observed('generation_worker',b'python\0-u\0manage.py\0generation_worker\0'))
        self.assertFalse(worker_process_observed('agent_worker',b'python\0manage.py\0generation_worker\0'))
        self.assertFalse(worker_process_observed('agent_worker',b'python\0-c\0other-code\0manage.py\0agent_worker\0'))
        self.assertFalse(worker_process_observed('agent_worker',b'sh\0-c\0python manage.py agent_worker\0'))
        self.assertFalse(worker_process_observed('agent_worker',b'python\0manage.py\0agent_worker\0--once\0'))
        self.assertFalse(worker_process_observed('other',b'python\0manage.py\0other\0'))
        self.assertFalse(worker_process_observed('agent_worker','python manage.py agent_worker'))

    def test_five_route_names_distinct(self):
        self.assertEqual(ENGINES,('custom','langchain','langgraph','llamaindex','langflow'))
