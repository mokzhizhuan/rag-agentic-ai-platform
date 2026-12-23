"""Hosted providers: catalogue safety, Docker secrets wiring and Haystack dispatch."""
from pathlib import Path
import json
import re
import unittest
from unittest.mock import MagicMock, patch

import yaml
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from ai_frameworks import haystack_engine
from ai_frameworks.engine import stream_with_engine
from chat.providers import ChatProviderError, _content_text, stream_generate
from config import text_providers
from config.text_providers import HOSTED_TEXT_PROVIDERS, TEXT_PROVIDERS
from core.authentication import TokenUser

ROOT = Path(__file__).resolve().parents[2]
KEY = "synthetic-key-for-tests"


class ProviderCatalogTests(TestCase):
    def test_reports_status_without_keys(self):
        client = APIClient()
        client.force_authenticate(user=TokenUser({"sub": "a"}))
        with patch.object(text_providers, "_read_secret", side_effect=lambda n: KEY if n == "mistral_api_key" else ""):
            response = client.get("/api/ai/providers/")
        rows = {r["id"]: r for r in response.data["providers"]}
        self.assertEqual(tuple(rows), TEXT_PROVIDERS)
        self.assertEqual({k for k, r in rows.items() if r["configured"] and r["external"]}, {"mistral"})
        self.assertEqual((rows["ollama"]["configured"], rows["ollama"]["external"]), (True, False))
        self.assertNotIn(KEY, json.dumps(response.data))
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_requires_sign_in(self):
        self.assertIn(APIClient().get("/api/ai/providers/").status_code, (401, 403))


@unittest.skipUnless((ROOT / "docker-compose.model-providers.yml").is_file(), "repository files are not in the image")
class ProviderSecretWiringTests(SimpleTestCase):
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


class HostedProviderTests(SimpleTestCase):
    def test_endpoints_are_fixed_https_chat_routes(self):
        for name, p in HOSTED_TEXT_PROVIDERS.items():
            self.assertRegex(p.endpoint, r"^https://[a-z0-9.\-]+/[a-z0-9/]*chat/completions$", name)
            self.assertEqual(p.base_url + "/chat/completions", p.endpoint)

    def test_new_providers_stream_text(self):
        lines = [b'data: {"choices":[{"delta":{"content":[{"type":"thinking","thinking":[]},{"type":"text","text":"Hi"}]}}]}',
                 b'data: {"choices":[{"delta":{"content":" there"},"finish_reason":"stop"}]}', b"data: [DONE]"]
        for name in ("mistral", "cohere", "nvidia", "sambanova"):
            reply = MagicMock(status_code=200)
            reply.__enter__.return_value = reply
            reply.iter_lines.return_value = lines
            with patch("chat.providers.hosted_text_key", return_value=KEY), patch("chat.providers.requests.post", return_value=reply) as post:
                self.assertEqual("".join(stream_generate("q", [], [], name, "s")), "Hi there")
            self.assertEqual(post.call_args.args[0], HOSTED_TEXT_PROVIDERS[name].endpoint)
            self.assertFalse(post.call_args.kwargs["allow_redirects"])

    def test_reasoning_parts_are_hidden(self):
        self.assertEqual(_content_text([{"type": "thinking", "text": "secret"}, {"type": "text", "text": "ok"}, 3]), "ok")
        self.assertEqual(_content_text(None), "")


class Generator:
    def __init__(self, parts, error=None): self.parts, self.error, self.sent = parts, error, 0

    def run(self, messages, streaming_callback):
        self.messages = messages
        for part in self.parts:
            streaming_callback(MagicMock(content=part))
            self.sent += 1
        if self.error:
            raise self.error


class HaystackTests(SimpleTestCase):
    def answer(self, generator, provider="ollama", **kwargs):
        with patch.object(haystack_engine, "get_haystack_model", return_value=(provider, generator)):
            return "".join(stream_with_engine("q", [], [], provider, system_override="s", engine="haystack", **kwargs))

    def test_streams_text_with_the_shared_prompt(self):
        generator = Generator(["Hel", "", "lo"])
        self.assertEqual(self.answer(generator), "Hello")
        self.assertEqual([m.role.value for m in generator.messages][0], "system")

    def test_errors_never_reveal_provider_details(self):
        with self.assertRaises(ChatProviderError) as caught:
            self.answer(Generator(["a"], RuntimeError(KEY)))
        self.assertNotIn(KEY, str(caught.exception))
        with self.assertRaises(ChatProviderError):
            self.answer(Generator([" "]))

    def test_closing_the_stream_stops_generation(self):
        generator = Generator(["x"] * 100_000)
        with patch.object(haystack_engine, "get_haystack_model", return_value=("ollama", generator)):
            stream = haystack_engine.stream_with_haystack("q", [], [], system_override="s")
            next(stream)
            stream.close()
        self.assertLess(generator.sent, 1000)

    def test_hosted_configuration_uses_the_mounted_key_only(self):
        with patch.object(haystack_engine, "hosted_text_key", return_value=KEY):
            _, model = haystack_engine.get_haystack_model("mistral")
        self.assertEqual((model.api_base_url, model.generation_kwargs["max_tokens"]), ("https://api.mistral.ai/v1", 1024))
        self.assertNotIn(KEY, repr(model))
        with patch.object(haystack_engine, "hosted_text_key", return_value=""):
            with self.assertRaisesMessage(haystack_engine.HaystackEngineError, "Cohere is not configured"):
                haystack_engine.get_haystack_model("cohere")

    def test_usage_reporting_is_off(self):
        import haystack.telemetry._telemetry as telemetry
        self.assertIsNone(telemetry.telemetry)
