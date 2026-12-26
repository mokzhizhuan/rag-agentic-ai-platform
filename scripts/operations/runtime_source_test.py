"""Source-model checks; actual Compose and PowerShell verification is separate."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from config.text_providers import HOSTED_TEXT_PROVIDERS


class RuntimeSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = yaml.safe_load((ROOT / 'docker-compose.yml').read_text())
        cls.services = cls.config['services']
        cls.settings = json.loads((ROOT / 'scripts/operations/runtime-settings.json').read_text())

    def test_exact_normal_service_selection(self):
        profiles = set(self.settings['COMPOSE_PROFILES'].split(','))
        active = {name for name, service in self.services.items()
                  if not service.get('profiles') or profiles.intersection(service['profiles'])}
        self.assertEqual(active, {'db', 'redis-cache', 'redis-broker', 'backend',
                                  'celery-worker', 'frontend', 'keycloak', 'langflow'})

    def test_profiles_not_inherited(self):
        for name in ('generation-worker', 'agent-worker'):
            self.assertEqual(self.services[name]['profiles'], ['phase13-legacy'])
        self.assertEqual(self.services['celery-worker']['profiles'], ['phase13-tasks'])
        for name in ('generation-worker', 'agent-worker', 'celery-worker'):
            self.assertNotIn('extends', self.services[name])

    def test_worker_config_preserved(self):
        for name in ('generation-worker', 'agent-worker', 'celery-worker'):
            worker = self.services[name]
            self.assertEqual(worker['environment']['RAG_DB_POOL'], '0')
            self.assertEqual(worker['secrets'], ['openai_api_key', 'langflow_api_key'] if name == 'celery-worker' else ['openai_api_key'])
            self.assertEqual(worker['volumes'], ['./backend:/app'])
            self.assertEqual(worker['depends_on']['db']['condition'], 'service_healthy')
            self.assertEqual(worker['restart'], 'unless-stopped')
        celery = self.services['celery-worker']
        for key in ('LANGFLOW_BASE_URL', 'LANGFLOW_ENABLED', 'LANGFLOW_TIMEOUT_SECONDS', 'LANGFLOW_FLOW_ID', 'LANGFLOW_RAG_FLOW_ID', 'LANGFLOW_RAG_API_ENABLED'):
            self.assertEqual(celery['environment'][key], self.services['backend']['environment'][key])
        self.assertEqual(celery['environment']['LANGFLOW_BENCHMARK_ENABLED'], '${LANGFLOW_BENCHMARK_ENABLED:-false}')
        self.assertIn('--concurrency=1', celery['command'][-1])
        self.assertIn('= celery || exit 2', celery['command'][-1])
        self.assertEqual(celery['stop_grace_period'], '930s')
        self.assertEqual(celery['depends_on']['redis-broker']['condition'], 'service_healthy')

    def test_network_isolation(self):
        for network in ('phase13_cache', 'phase13_broker'):
            self.assertIs(self.config['networks'][network]['internal'], True)
        self.assertNotIn('phase13_broker', self.services['backend']['networks'])
        self.assertIn('phase13_broker', self.services['celery-worker']['networks'])
        for name in ('redis-cache', 'redis-broker'):
            self.assertNotIn('ports', self.services[name])

    def test_scoped_security(self):
        for name in ('backend', 'generation-worker', 'agent-worker', 'celery-worker'):
            self.assertIn('no-new-privileges:true', self.services[name]['security_opt'])
        for service in self.services.values():
            self.assertFalse(service.get('privileged', False))
            self.assertNotEqual(service.get('network_mode'), 'host')
            for port in service.get('ports', []):
                self.assertTrue(port.startswith('127.0.0.1:'))
            for volume in service.get('volumes', []):
                self.assertNotIn('docker.sock', volume)

    def test_persisted_settings_allowlist(self):
        self.assertEqual(self.settings, {
            'COMPOSE_PROFILES': 'phase13-cache,phase13-tasks',
            'RAG_TASK_EXECUTION_MODE': 'celery', 'RAG_AGENT_CACHE_BACKEND': 'redis',
            'RAG_PHASE13_DJANGO_CACHE': '1', 'RAG_PHASE13_QUOTAS': '1',
            'RAG_DB_POOL': '1', 'RAG_DB_POOL_MAX': '4', 'RAG_AI_RESOURCES': '1'})
        for key in self.settings.keys() - {'COMPOSE_PROFILES'}:
            self.assertIn('${' + key + ':-', self.services['backend']['environment'][key])

    def test_volumes_preserved(self):
        self.assertEqual(set(self.config['volumes']), {'pg_data', 'langflow_data', 'phase13_broker_data'})
        self.assertIn('pg_data:/var/lib/postgresql/data', self.services['db']['volumes'])
        self.assertIn('langflow_data:/app/langflow', self.services['langflow']['volumes'])


class ProviderSecretWiringTests(unittest.TestCase):
    """Every provider key must come from a Docker secret, in every service that generates text."""

    def test_overlay_script_and_interface_list_every_provider(self):
        secrets = {p.secret for p in HOSTED_TEXT_PROVIDERS.values()}
        overlay = yaml.safe_load((ROOT / "docker-compose.model-providers.yml").read_text())
        self.assertEqual(set(overlay["secrets"]), secrets)
        for name, row in overlay["secrets"].items():
            self.assertEqual(row, {"file": f"./secrets/{name}.txt"})
        for service in overlay["services"].values():
            self.assertEqual(set(service["secrets"]), secrets)
        script = (ROOT / "scripts/operations/configure-model-provider-secrets.ps1").read_text()
        listed = re.search(r"\$providers = @\(([^)]*)\)", script).group(1)
        self.assertEqual(set(re.findall(r"'(\w+)'", listed)), set(HOSTED_TEXT_PROVIDERS))
        frontend = (ROOT / "frontend/src/services/textProviders.ts").read_text()
        self.assertEqual(re.findall(r"\{ id: '(\w+)'", frontend), list(HOSTED_TEXT_PROVIDERS))

    def test_no_key_variables_in_environment_files(self):
        for path in (".env.example", "docker-compose.yml", "docker-compose.model-providers.yml"):
            self.assertIsNone(re.search(r"(?m)^\s*[A-Z_]+_API_KEY\s*[:=]", (ROOT / path).read_text()), path)


class IdentityThemeTests(unittest.TestCase):
    """The sign-in and account pages must be mounted, selected and coloured like the app."""

    THEME = ROOT / 'keycloak/themes/rag-workspace'

    def test_theme_is_mounted_and_selected(self):
        compose = yaml.safe_load((ROOT / 'docker-compose.yml').read_text())
        self.assertIn('./keycloak/themes/rag-workspace:/opt/keycloak/themes/rag-workspace:ro',
                      compose['services']['keycloak']['volumes'])
        realm = json.loads((ROOT / 'keycloak/rag-app-realm.json').read_text(encoding='utf-8'))
        self.assertEqual((realm['loginTheme'], realm['accountTheme']), ('rag-workspace', 'rag-workspace'))

    def test_colours_match_the_application(self):
        def palettes(path):
            blocks = re.findall(r'\{([^{}]*--canvas:[^{}]*)\}', path.read_text(encoding='utf-8'))
            return [dict(re.findall(r'(--[\w-]+):([^;]+);', block)) for block in blocks]

        expected = palettes(ROOT / 'frontend/src/tokens.css')
        self.assertEqual(len(expected), 2)
        for path in ('login/resources/css/workspace.css', 'account/resources/css/workspace-account.css'):
            self.assertEqual(palettes(self.THEME / path), expected, path)

    def test_referenced_files_exist(self):
        for path in self.THEME.glob('*/resources/css/*.css'):
            for target in re.findall(r'url\(([^)]+)\)', path.read_text(encoding='utf-8')):
                self.assertTrue((path.parent / target).is_file(), f'{path.name}: {target}')
        for kind in ('login', 'account'):
            values = dict(line.split('=', 1) for line in (self.THEME / kind / 'theme.properties').read_text().split('\n') if '=' in line)
            own = [name for name in values.get('styles', '').split() if 'workspace' in name] + [values[k] for k in ('logo',) if k in values]
            for name in own:
                self.assertTrue((self.THEME / kind / 'resources' / name).is_file(), name)


class NetworkStackTests(unittest.TestCase):
    """compose.self-hosted.yml is reachable by other computers, so keep its surface small."""

    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / 'compose.self-hosted.yml').read_text(encoding='utf-8')
        cls.services = yaml.safe_load(cls.text)['services']

    def test_only_the_https_gateway_is_published(self):
        published = {name: service['ports'] for name, service in self.services.items() if 'ports' in service}
        self.assertEqual(published, {'gateway': ['80:80', '443:443']})
        self.assertIn('tls internal', (ROOT / 'deploy/network/Caddyfile').read_text(encoding='utf-8'))

    def test_no_development_servers_or_source_mounts(self):
        for word in ('runserver', 'start-dev', 'npm run dev', './backend:/app', './frontend:/app'):
            self.assertNotIn(word, self.text)
        self.assertEqual(self.services['backend']['environment']['DJANGO_DEBUG'], '0')

    def test_passwords_come_from_docker_secrets(self):
        for name, service in self.services.items():
            for key, value in service.get('environment', {}).items():
                if ('PASSWORD' in key or 'SECRET' in key or 'API_KEY' in key) and not key.endswith('_FILE'):
                    self.fail(f'{name} sets {key} in its environment')
        for name in ('backend', 'celery-worker', 'migrate'):
            self.assertEqual(self.services[name]['secrets'], ['django_secret_key', 'postgres_password'])

    def test_cloud_services_are_off(self):
        for name in ('backend', 'celery-worker'):
            environment = self.services[name]['environment']
            self.assertEqual((environment['AI_PROVIDER'], environment['EMBEDDING_PROVIDER']), ('ollama', 'ollama'))
            for key in ('RAG_LANGSMITH_ENABLED', 'RAG_LANGFUSE_ENABLED', 'LANGSMITH_TRACING'):
                self.assertEqual(environment[key], 'false')

    def test_online_provider_keys_are_an_opt_in_overlay(self):
        overlay = yaml.safe_load((ROOT / 'compose.self-hosted.providers.yml').read_text(encoding='utf-8'))
        keys = {p.secret for p in HOSTED_TEXT_PROVIDERS.values()} | {'openai_api_key'}
        self.assertEqual(overlay['secrets'], {name: {'file': f'./secrets/{name}.txt'} for name in keys})
        self.assertEqual({name: set(row['secrets']) for name, row in overlay['services'].items()},
                         {'backend': keys, 'celery-worker': keys})
        self.assertNotIn('_api_key', self.text)

    def test_models_stay_loaded_between_questions(self):
        # Resource admission unloads the model after 60 seconds by default, so each pause costs a reload.
        for name in ('backend', 'celery-worker'):
            self.assertEqual(self.services[name]['environment'].get('RAG_AI_KEEP_ALIVE_SECONDS'), '900')

    def test_answers_use_five_passages(self):
        for name in ('backend', 'celery-worker'):
            self.assertEqual(self.services[name]['environment'].get('RAG_TOP_K'), '5')

    def test_data_is_separate_from_the_development_stack(self):
        self.assertEqual(yaml.safe_load(self.text)['name'], 'rag-workspace-network')

    def test_container_script_keeps_linux_line_endings(self):
        self.assertNotIn(b'\r', (ROOT / 'deploy/network/keycloak-admin.sh').read_bytes())
        self.assertIn('deploy/network/*.sh text eol=lf', (ROOT / '.gitattributes').read_text(encoding='utf-8'))

    def test_setup_script_is_plain_ascii(self):
        # Windows PowerShell 5.1 misreads other characters in a file without a byte order mark.
        (ROOT / 'scripts/self-hosted/network.ps1').read_bytes().decode('ascii')


class StagingServerTests(unittest.TestCase):
    """compose.staging.yml is meant for a public server, so its rules are checked on the rendered result."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('staging', ROOT / 'deploy/staging/prepare.py')
        cls.staging = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.staging)

    @unittest.skipUnless(shutil.which('docker'), 'Docker Compose is not installed')
    def test_rendered_configuration_follows_the_rules_and_breaks_are_found(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder, 'env'); env.write_text('RAG_HOST=staging.example.com\nCOMPOSE_PROFILES=bundled-ollama\n')
            files = ('--env-file', str(env), *self.staging.FILES[2:])
            with unittest.mock.patch.object(self.staging, 'FILES', files):
                config = self.staging.rendered()
        self.assertEqual(self.staging.problems(config), [])
        self.assertEqual(set(config['services']), {'gateway', 'db', 'keycloak', 'migrate', 'backend', 'celery-worker', 'redis-cache', 'redis-broker', 'ollama'})
        for name, change, words in (
                ('db', dict(ports=[{'published': '5432'}]), 'publishes'), ('backend', dict(privileged=True), 'access to the host'),
                ('celery-worker', dict(volumes=['/var/run/docker.sock']), 'control Docker'), ('backend', dict(cap_drop=None), 'privileges'),
                ('ollama', dict(mem_limit=None), 'limits'), ('redis-cache', dict(user=''), 'root'), ('backend', dict(healthcheck={}), 'health check'),
                ('backend', dict(environment={'POSTGRES_PASSWORD': 'x'}), 'POSTGRES_PASSWORD'), ('db', dict(networks={'edge': None}), 'internet'),
                ('db', dict(networks={'web': None}), 'stored data'), ('ollama', dict(mem_limit=8 * 1024 ** 3), 'add up')):
            changed = copy.deepcopy(config)
            changed['services'][name].update(change)
            self.assertIn(words, ' '.join(self.staging.problems(changed)), change)

    def test_setup_writes_private_settings_once_and_refuses_bad_names(self):
        with tempfile.TemporaryDirectory() as folder, unittest.mock.patch.multiple(
                self.staging, PRIVATE=Path(folder, 'private'), ENV=Path(folder, 'env')), contextlib.redirect_stdout(io.StringIO()) as out:
            self.staging.setup('staging.example.com')
            values = {p.name: p.read_text() for p in Path(folder, 'private').glob('*.txt')}
            self.staging.setup('staging.example.com')
            self.assertEqual(values, {p.name: p.read_text() for p in Path(folder, 'private').glob('*.txt')})
            self.assertEqual((len(set(values.values())), oct(Path(folder, 'private').stat().st_mode & 0o777)), (3, '0o700'))
            self.assertFalse([v for v in values.values() if v in out.getvalue()])
            realm = json.loads(Path(folder, 'private/realm.json').read_text())
            self.assertFalse(realm['registrationAllowed'])
            for name in ('https://x.example.com', 'x.example.com:443', 'x.example.com/a', '-x.com', '10.0.0.1', '', 'other.example.com'):
                with self.assertRaises(SystemExit):
                    self.staging.setup(name)


if __name__ == '__main__':
    unittest.main()
