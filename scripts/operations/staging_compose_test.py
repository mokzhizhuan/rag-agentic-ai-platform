"""compose.staging.yml is meant for a public server, so its rules are checked on the rendered result. Needs Docker Compose."""
import copy
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[2]


class StagingComposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('staging', ROOT / 'deploy/staging/prepare.py')
        cls.staging = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.staging)

    def test_rendered_configuration_follows_the_rules_and_breaks_are_found(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder, 'env'); env.write_text('RAG_HOST=staging.example.com\nCOMPOSE_PROFILES=bundled-ollama\n')
            files = ('--env-file', str(env), *self.staging.FILES[2:])
            with unittest.mock.patch.object(self.staging, 'FILES', files), unittest.mock.patch.dict(os.environ):
                os.environ.pop('COMPOSE_PROFILES', None)  # Set by CI; it would override the file.
                config = self.staging.rendered()
        self.assertEqual(self.staging.problems(config), [])
        manifest = self.staging.manifest(config)
        self.assertEqual(manifest["published_ports"], ["gateway:443/tcp", "gateway:80/tcp"])
        self.assertEqual({m["app"] for m in manifest["migrations"]} >= {"chat", "connectors", "knowledge", "enterprise_workflows"}, True)
        self.assertIn("RAG_SOURCES", manifest["environment"])
        self.assertIn("RAG_RESEARCH_READER", manifest["feature_defaults"])
        self.assertNotIn("staging.example.com", str(manifest))
        self.assertEqual(manifest["interfaces"]["api"]["api/chat/ask-stream/"], {"POST": "chat"})
        self.assertIn("rag-user", manifest["interfaces"]["roles"])
        self.assertTrue(all(manifest["release_blockers"].values()))
        self.assertEqual(set(config['services']), {'gateway', 'db', 'keycloak', 'migrate', 'backend', 'celery-worker', 'redis-cache', 'redis-broker', 'ollama'})
        self.assertIn('OLLAMA_EMBED_MAPPED=1', self.staging.advice(config)[0])
        followed = copy.deepcopy(config); followed['services']['backend']['environment']['OLLAMA_EMBED_MAPPED'] = '1'
        self.assertEqual(self.staging.advice(followed), [])
        for name, change, words in (
                ('db', dict(ports=[{'published': '5432'}]), 'publishes'), ('backend', dict(privileged=True), 'access to the host'),
                ('celery-worker', dict(volumes=['/var/run/docker.sock']), 'control Docker'), ('backend', dict(cap_drop=None), 'privileges'),
                ('ollama', dict(mem_limit=None), 'limits'), ('redis-cache', dict(user=''), 'root'), ('backend', dict(healthcheck={}), 'health check'),
                ('backend', dict(environment={'POSTGRES_PASSWORD': 'x'}), 'POSTGRES_PASSWORD'), ('db', dict(networks={'edge': None}), 'internet'), ('backend', dict(environment={'RAG_ACCESS_MODE': 'shadow'}), 'enforce'), ('backend', dict(environment={'RAG_RESEARCH_ROUTING': '1'}), 'at least 6 GB'),
                ('db', dict(networks={'web': None}), 'stored data'), ('ollama', dict(mem_limit=8 * 1024 ** 3), 'add up')):
            changed = copy.deepcopy(config)
            changed['services'][name].update(change)
            self.assertIn(words, ' '.join(self.staging.problems(changed)), change)


if __name__ == '__main__':
    unittest.main()
