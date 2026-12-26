"""Phase 16 capability discovery API tests.

No database fixtures, network calls, model inference or real
Keycloak credentials are required.
"""

from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from ai_frameworks.capabilities import catalog
from core.test_people import USER, people


URL = "/api/ai/capabilities/"


@people(database=False)
class CapabilityApiTests(SimpleTestCase):

    def setUp(self):
        self.client = APIClient()

    def authenticate(self, owner="phase16-test-owner-a"):
        self.client.force_authenticate(
            user=SimpleNamespace(
                is_authenticated=True,
                sub=owner,
                username=owner,
                roles=[USER],
            )
        )

    def test_anonymous_access_rejected(self):
        response = self.client.get(URL)
        self.assertIn(response.status_code, (401, 403))

    def test_authenticated_access(self):
        self.authenticate()
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)

    def test_schema_and_scope(self):
        self.authenticate()
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["schema"],
                         "ai-capabilities-v1")
        self.assertEqual(response.json()["scope"],
                         "static_capability_contract")

    def test_runtime_availability_not_claimed(self):
        self.authenticate()
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.json()["runtime_verified"], False)

    def test_no_store_header(self):
        self.authenticate()
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_post_rejected(self):
        self.authenticate()
        response = self.client.post(URL, {}, format="json")
        self.assertIn(response.status_code, (403, 405))

    def test_put_rejected(self):
        self.authenticate()
        response = self.client.put(URL, {}, format="json")
        self.assertIn(response.status_code, (403, 405))

    def test_delete_rejected(self):
        self.authenticate()
        response = self.client.delete(URL)
        self.assertIn(response.status_code, (403, 405))

    def test_catalog_inventory(self):
        self.authenticate()
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(len(data["frameworks"]), 6)
        self.assertEqual(len(data["operations"]), 8)
        self.assertEqual(len(data["capabilities"]), 33)

    def test_response_matches_static_catalog(self):
        self.authenticate()
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), catalog())

    def test_no_owner_specific_data(self):
        self.authenticate("phase16-test-owner-a")
        first = self.client.get(URL)

        self.authenticate("phase16-test-owner-b")
        second = self.client.get(URL)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json(), second.json())

        self.assertNotIn(
            "phase16-test-owner",
            second.content.decode("utf-8"),
        )

    def test_environment_values_not_exposed(self):
        self.authenticate()

        synthetic = "phase16-synthetic-private-value"

        with patch.dict("os.environ", {
            "OPENAI_API_KEY": synthetic,
            "LANGFLOW_API_KEY": synthetic,
            "OLLAMA_BASE_URL": synthetic,
            "DATABASE_PASSWORD": synthetic,
        }):
            response = self.client.get(URL)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(
            synthetic,
            response.content.decode("utf-8"),
        )
        self.assertEqual(response.json(), catalog())

    def test_no_provider_or_socket_calls(self):
        self.authenticate()

        with patch("requests.sessions.Session.request",
                   side_effect=AssertionError("HTTP call prohibited")), \
             patch("socket.socket.connect",
                   side_effect=AssertionError("Network prohibited")):

            response = self.client.get(URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), catalog())


@people(database=False)
class CapabilityAdditionalTests(SimpleTestCase):

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(
            user=SimpleNamespace(
                is_authenticated=True,
                sub="phase16-test-owner",
                username="phase16-test-owner",
                roles=[USER],
            )
        )

    def test_patch_rejected(self):
        response = self.client.patch(URL, {}, format="json")
        self.assertIn(response.status_code, (403, 405))

    def test_invalid_bearer_token_rejected(self):
        client = APIClient()
        client.credentials(
            HTTP_AUTHORIZATION="Bearer invalid-phase16-token"
        )
        response = client.get(URL)
        self.assertEqual(response.status_code, 401)

    def test_query_parameters_do_not_execute(self):
        response = self.client.get(URL, {
            "engine": "unknown",
            "operation": "execute",
            "provider": "openai",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), catalog())

    def test_dispatcher_inventory_compatible(self):
        from ai_frameworks.capabilities import ENGINES
        from ai_frameworks.engine import SUPPORTED_ENGINES
        from ai_frameworks.capabilities import CHAT_ONLY_ENGINES
        self.assertEqual(tuple(SUPPORTED_ENGINES), (*ENGINES[:-1], *CHAT_ONLY_ENGINES))

    def test_quality_inventory_compatible(self):
        from ai_frameworks.capabilities import ENGINES
        from ai_frameworks.evaluation.quality_contract import (
            ENGINES as QUALITY_ENGINES,
        )
        self.assertEqual(tuple(QUALITY_ENGINES), ENGINES)

    def test_readiness_and_benchmark_inventory_compatible(self):
        from ai_frameworks.capabilities import ENGINES
        from core.integration import ENGINES as READINESS_ENGINES
        from ai_frameworks.benchmarks.runner import BENCHMARK_ENGINES

        self.assertEqual(tuple(READINESS_ENGINES), ENGINES)
        self.assertEqual(tuple(BENCHMARK_ENGINES), ENGINES)
