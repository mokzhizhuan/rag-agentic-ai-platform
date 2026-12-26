from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.rbac_policy import ROUTES
from . import ai_observability as obs
from .models import AiRun, ModelUsage
from core.test_people import ENGINEER, people, signed_in

URL = "/api/knowledge/ai-metrics/"
RESULT = dict(mode="agent", status="answered", confidence=.8, evidence=[dict(excerpt="private text")], rounds=2,
              timings=dict(embedding=5., total=20.), answer="private answer",
              model=dict(route="local", input_tokens=3, output_tokens=4, cost_micros=0, calls=1, budget_reached=False))


@people()
class ObservabilityTests(TestCase):
    def record(self, owner="a", ms=20., **changes):
        obs.record(owner, "What is private?", dict(RESULT, **changes), ms)

    def test_content_is_never_stored(self):
        self.record()
        stored = str(list(AiRun.objects.values()))
        self.assertNotIn("private", stored)
        self.assertIn("agent", stored)

    def test_summary_is_per_owner_with_percentiles(self):
        for ms in range(1, 101):
            self.record(ms=float(ms))
        self.record(owner="b", ms=9999.)
        row = obs.summarize("a")["modes"]["agent"]
        self.assertEqual((row["runs"], row["p50_ms"], row["p95_ms"]), (100, 50, 95))
        self.assertEqual(row["by_language"], {"en": 100})

    def test_outcomes_and_usage(self):
        self.record(); self.record(status="no_evidence"); obs.record_failure("a", "ml", "hi there", 5.)
        ModelUsage.objects.create(owner_sub="a", day=timezone.now().date(), route="local", calls=2, input_tokens=9)
        ModelUsage.objects.create(owner_sub="b", day=timezone.now().date(), route="local", calls=7)
        result = obs.summarize("a")
        self.assertEqual(result["modes"]["agent"]["statuses"], {"answered": 1, "no_evidence": 1})
        self.assertEqual(result["modes"]["ml"]["statuses"], {"error": 1})
        self.assertEqual([(u["route"], u["calls"]) for u in result["usage"]], [("local", 2)])

    def test_old_runs_are_excluded_and_purged(self):
        self.record()
        AiRun.objects.update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(obs.summarize("a")["modes"], {})
        self.assertEqual(obs.purge(30), 1)

    def test_recording_failure_does_not_break_search(self):
        with patch.object(AiRun.objects, "create", side_effect=DatabaseError):
            self.record()

    def test_api(self):
        client = APIClient()
        self.assertIn(client.get(URL).status_code, (401, 403))
        client.force_authenticate(user=signed_in("a", ENGINEER))
        self.record()
        self.assertEqual(client.get(URL).data["modes"]["agent"]["runs"], 1)
        for query in ("?days=0", "?days=91", "?days=x", "?days=" + "9"*5000, "?owner=b"):
            self.assertEqual(client.get(URL + query).status_code, 400)
        self.assertEqual(ROUTES["api/knowledge/ai-metrics/"]["methods"], {"GET": "engineering"})
