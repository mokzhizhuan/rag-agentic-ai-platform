"""Usage limits against the real ledger table."""
import threading
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test import TestCase, TransactionTestCase

from . import model_router as router
from .model_router import BudgetExceeded, ModelRouter, Route
from .models import ModelUsage

SMALL = Route("small", "s", tier=1)
LARGE = Route("large", "l", tier=3)
PAID = Route("paid", "p", tier=1, input_cost=Decimal("1"), output_cost=Decimal("1"))


def reply(tokens=10):
    return lambda prompt, limit: ("ok", tokens, tokens)


class LedgerTests(TestCase):
    def setUp(self):
        self.calls = []
        p = patch.object(router, "sleep"); p.start(); self.addCleanup(p.stop)

    def make(self, routes, **options):
        def provider(route):
            def call(prompt, limit):
                self.calls.append(route.name)
                return self.replies.get(route.name, reply())(prompt, limit)
            return call
        self.replies = options.pop("replies", {})
        return ModelRouter(routes, provider, **options)

    def usage(self, owner="u"):
        return {r.route: (r.calls, r.failures, r.input_tokens, r.output_tokens, r.cost_micros, r.reserved_tokens)
                for r in ModelUsage.objects.filter(owner_sub=owner)}

    def test_actual_usage_is_recorded(self):
        result = self.make([SMALL, LARGE]).generate("hello", "u", difficulty=1)
        self.assertEqual((result["answer"], result["route"], result["cost_micros"]), ("ok", "small", 0))
        self.assertEqual(self.usage(), {"small": (1, 0, 10, 10, 0, 0)})

    def test_transient_failure_falls_back_and_is_recorded(self):
        def fail(*_):
            raise TimeoutError
        result = self.make([SMALL, LARGE], replies={"small": fail}).generate("hello", "u", difficulty=1)
        self.assertEqual(result["route"], "large")
        self.assertEqual(self.calls, ["small", "small", "large"])
        self.assertEqual(self.usage()["small"][:2], (2, 2))

    def test_open_circuit_skips_the_route(self):
        def fail(*_):
            raise TimeoutError
        model = self.make([SMALL, LARGE], replies={"small": fail})
        model.generate("hello", "u", difficulty=1); self.calls.clear()
        model.generate("hello", "u", difficulty=1)
        self.assertEqual(self.calls, ["large"])

    def test_paid_route_is_off_without_a_cost_budget(self):
        self.assertEqual(self.make([PAID, LARGE]).generate("hello", "u", difficulty=1)["route"], "large")
        with self.assertRaises(BudgetExceeded):
            self.make([PAID]).generate("hello", "u", difficulty=1)
        self.assertNotIn("paid", self.calls)

    def test_paid_route_within_budget(self):
        result = self.make([PAID], daily_cost_micros=10_000).generate("hello", "u", difficulty=1)
        self.assertEqual((result["route"], result["cost_micros"]), ("paid", 20))

    def test_daily_token_limit_is_per_owner(self):
        model = self.make([SMALL], daily_tokens=600, replies={"small": reply(150)})
        model.generate("hello", "u", difficulty=1)
        with self.assertRaises(BudgetExceeded):
            model.generate("hello", "u", difficulty=1)
        model.generate("hello", "v", difficulty=1)
        self.assertEqual(self.calls, ["small", "small"])

    def test_invalid_reply_releases_nothing_silently(self):
        with self.assertRaises(ValueError):
            self.make([SMALL], replies={"small": lambda *_: ("", 1, 1)}).generate("hello", "u", difficulty=1)
        self.assertEqual(self.usage()["small"][1], 1)
        self.assertEqual(self.usage()["small"][5], 0)

    def test_prompt_and_answer_are_not_stored(self):
        self.make([SMALL]).generate("private prompt", "u", difficulty=1)
        self.assertNotIn("private", str(list(ModelUsage.objects.values())))


class ConcurrentLedgerTests(TransactionTestCase):
    def test_parallel_calls_cannot_overspend(self):
        barrier, outcomes = threading.Barrier(6), []
        def provider(route):
            return lambda prompt, limit: ("ok", 100, 100)
        model = ModelRouter([SMALL], provider, daily_tokens=1000)
        def work():
            try:
                barrier.wait(5)
                model.generate("hello", "u", difficulty=1)
                outcomes.append("ok")
            except BudgetExceeded:
                outcomes.append("limit")
            finally:
                connection.close()
        threads = [threading.Thread(target=work) for _ in range(6)]
        [t.start() for t in threads]; [t.join(20) for t in threads]
        self.assertEqual(len(outcomes), 6)
        row = ModelUsage.objects.get()
        self.assertLessEqual(row.input_tokens + row.output_tokens, 1000)
        self.assertEqual(row.calls, outcomes.count("ok"))
        self.assertIn("limit", outcomes)
