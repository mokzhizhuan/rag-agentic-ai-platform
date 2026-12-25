"""Ledger and cooldown behaviour under failure. Redis cases need RAG_TEST_REDIS_PORT and skip without it."""
import json
import os
import threading
import unittest
from datetime import timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from . import route_health
from .model_router import (BudgetExceeded, Cancelled, DuplicateRequest, ModelRouter, ProviderRejected, Route,
                           expire, ollama_provider, reconcile)
from .models import ModelReservation, ModelUsage
from .route_health import LocalHealth, SharedHealth, route_key

LOCAL = Route("small", "small", 1)
PAID = Route("paid", "paid", 1, Decimal("1"), Decimal("2"), "cloud")
REDIS_PORT = os.getenv("RAG_TEST_REDIS_PORT")


def router(*replies, routes=(LOCAL,), **settings):
    """Each reply is a result or an exception, used in order; the last one repeats."""
    left = list(replies)

    def provider(route):
        def call(prompt, limit):
            reply = left.pop(0) if len(left) > 1 else left[0]
            if isinstance(reply, BaseException):
                raise reply
            return reply(prompt, limit) if callable(reply) else reply
        return call
    return ModelRouter(routes, provider, **settings)


def totals(owner="u"):
    row = ModelUsage.objects.filter(owner_sub=owner).first()
    return row and dict(used=row.input_tokens + row.output_tokens, held=row.reserved_tokens,
                        uncertain=row.uncertain_tokens, calls=row.calls, failures=row.failures, micros=row.cost_micros)


@patch("knowledge.model_router.sleep", lambda s: None)
class SettlementTests(TestCase):
    def test_repeated_delivery_runs_once(self):
        seen, model, key = [], None, uuid4()
        model = router(lambda p, n: (seen.append(p) or "ok", 5, 5))
        model.generate("hello", "u", difficulty=1, request_id=key)
        with self.assertRaises(DuplicateRequest):
            model.generate("hello", "u", difficulty=1, request_id=key)
        self.assertEqual((len(seen), totals()["used"], totals()["calls"]), (1, 10, 1))
        model.generate("hello", "other", difficulty=1, request_id=key)  # IDs are scoped by owner.

    def test_unknown_outcome_is_held_not_refunded(self):
        with self.assertRaises(RuntimeError):
            router(TimeoutError()).generate("hello", "u", difficulty=1, limit=100)
        now = totals()
        self.assertEqual((now["used"], now["held"], now["failures"]), (0, 0, 2))
        self.assertGreater(now["uncertain"], 200)
        with self.assertRaises(BudgetExceeded):
            router(("ok", 1, 1), daily_tokens=now["uncertain"] + 50).generate("hello", "u", difficulty=1, limit=100)

    def test_certain_refusal_is_returned(self):
        result = router(ProviderRejected("busy", reason="rate_limited"), ("ok", 3, 4)).generate("hello", "u", difficulty=1)
        self.assertEqual((result["fallback_reason"], result["attempts"]), ("rate_limited", 2))
        self.assertEqual((totals()["uncertain"], totals()["used"]), (0, 7))
        self.assertEqual(list(ModelReservation.objects.order_by("attempt").values_list("status", flat=True)),
                         ["released", "settled"])

    def test_reported_use_of_an_unusable_reply_is_charged(self):
        with self.assertRaises(ValueError):
            router(("  ", 7, 3)).generate("hello", "u", difficulty=1)
        self.assertEqual((totals()["used"], totals()["uncertain"]), (10, 0))

    def test_lost_worker_expires_then_reconciles_once(self):
        model, key = router(("ok", 1, 1)), uuid4()
        row = model._reserve(LOCAL, "u", 500, 0, key, 1, 30)
        self.assertEqual(expire(), 0)
        ModelReservation.objects.filter(pk=row.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual((expire(), expire()), (1, 0))
        self.assertEqual((totals()["held"], totals()["uncertain"]), (0, 500))
        self.assertTrue(reconcile("u", key, 1, (20, 30, 0)))
        self.assertFalse(reconcile("u", key, 1, (20, 30, 0)))
        self.assertEqual((totals()["used"], totals()["uncertain"], totals()["calls"]), (50, 0, 1))

    def test_failed_settlement_stays_counted(self):
        with patch("knowledge.model_router._close", side_effect=RuntimeError("database")):
            with self.assertRaises(RuntimeError):
                router(("ok", 5, 5)).generate("hello", "u", difficulty=1, limit=100)
        self.assertGreater(totals()["held"], 100)  # Counted until expiry, never given back silently.

    def test_retry_after_is_honoured_and_bounded(self):
        waits = []

        def wait(seconds):
            waits.append(seconds)
            sleep(seconds)
        with patch("knowledge.model_router.sleep", wait):
            router(ProviderRejected("busy", retry_after=.2), ("ok", 1, 1)).generate("a", "u", difficulty=1)
            self.assertTrue(len(waits) == 1 and .2 <= waits[0] < .4)
            with self.assertRaises(RuntimeError):
                router(ProviderRejected("busy", retry_after=9999)).generate("a", "u", difficulty=1, timeout=5)
        self.assertEqual(len(waits), 1)  # Never sleep past the deadline.

    def test_cancelled_and_expired_requests_do_not_start(self):
        model = router(("ok", 1, 1))
        with self.assertRaises(Cancelled):
            model.generate("a", "u", difficulty=1, cancelled=lambda: True)
        with self.assertRaises(ValueError):
            model.generate("a", "u", difficulty=1, timeout=0)
        self.assertIsNone(totals())

    def test_personal_data_never_reaches_the_paid_route(self):
        model = router(("ok", 1, 1), routes=(PAID,), daily_cost_micros=10**9)
        with self.assertRaises(RuntimeError):
            model.generate("mail alice@example.com", "u", difficulty=1)
        self.assertEqual(ModelReservation.objects.count(), 0)


class LastBudgetTests(TransactionTestCase):
    def race(self, count, work):
        barrier, results = threading.Barrier(count), []

        def run():
            barrier.wait()
            try:
                work()
                results.append("ok")
            except Exception as exc:
                results.append(type(exc).__name__)
            finally:
                connections.close_all()
        threads = [threading.Thread(target=run) for _ in range(count)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        return results

    def test_last_paid_budget_is_spent_once(self):
        prompt, limit = "hello", 100
        price = PAID.cost(len(prompt) // 2 + 64, limit)

        def slow(p, n):
            sleep(.05)
            return "ok", 66, 100
        model = router(slow, routes=(PAID,), daily_cost_micros=price)
        results = self.race(8, lambda: model.generate(prompt, "u", difficulty=1, limit=limit))
        self.assertEqual((results.count("ok"), results.count("BudgetExceeded")), (1, 7))
        self.assertLessEqual(totals()["micros"], price)

    def test_same_request_in_parallel_runs_once(self):
        calls, key = [], uuid4()
        model = router(lambda p, n: (calls.append(1) or "ok", 5, 5))
        results = self.race(6, lambda: model.generate("hello", "u", difficulty=1, request_id=key))
        self.assertEqual((results.count("ok"), results.count("DuplicateRequest"), len(calls)), (1, 5, 1))
        self.assertEqual((totals()["used"], totals()["held"]), (10, 0))


class Upstream(BaseHTTPRequestHandler):
    """A local stand-in for Ollama: real sockets, scripted behaviour."""
    script, closed = [], threading.Event()

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if type(step) is int:
            self.send_response(step)
            self.send_header("Retry-After", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        try:
            for item in step:
                if type(item) is float:
                    sleep(item)
                    continue
                self.wfile.write(json.dumps(item).encode() + b"\n")
                self.wfile.flush()
        except OSError:
            self.closed.set()

    def log_message(self, *args):
        pass


class UpstreamTests(TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        Upstream.closed.clear()
        for item in (patch.dict(os.environ, OLLAMA_BASE_URL=f"http://127.0.0.1:{self.server.server_port}"),
                     patch("knowledge.model_router.sleep", lambda s: None)):
            item.start()
            self.addCleanup(item.stop)

    def ask(self, *script, **settings):
        Upstream.script = list(script)
        return ModelRouter([LOCAL], ollama_provider).generate("hello", "u", difficulty=1, **settings)

    def test_rate_limit_then_answer(self):
        result = self.ask(429, [{"response": "Hel"}, {"response": "lo"}, {"done": True, "prompt_eval_count": 4, "eval_count": 2}])
        self.assertEqual((result["answer"], result["fallback_reason"], totals()["used"]), ("Hello", "rate_limited", 6))
        self.assertIsNotNone(result["first_token_ms"])

    def test_broken_stream_is_uncertain(self):
        with self.assertRaises(RuntimeError):
            self.ask([{"response": "Hel"}])
        self.assertGreater(totals()["uncertain"], 0)

    def test_deadline_and_cancel_close_the_upstream(self):
        slow = [x for _ in range(100) for x in ({"response": "a"}, .02)]
        start = monotonic()
        with self.assertRaises((RuntimeError, TimeoutError)):
            self.ask(slow, timeout=.3)
        self.assertLess(monotonic() - start, 1.5)
        self.assertTrue(Upstream.closed.wait(2))
        Upstream.closed.clear()
        stop = monotonic() + .2
        with self.assertRaises(Cancelled):
            self.ask(slow, cancelled=lambda: monotonic() > stop)
        self.assertTrue(Upstream.closed.wait(2))
        self.assertEqual(ModelReservation.objects.order_by("pk").last().reason, "cancelled")

    def test_refused_connection_owes_nothing(self):
        with patch.dict(os.environ, OLLAMA_BASE_URL="http://127.0.0.1:9"), self.assertRaises(RuntimeError):
            ModelRouter([LOCAL], ollama_provider).generate("hello", "u", difficulty=1)
        self.assertEqual((totals()["used"], totals()["held"], totals()["uncertain"]), (0, 0, 0))


class CooldownRules:
    def test_threshold_probe_and_recovery(self):
        with patch.object(route_health, "COOLDOWN", .15):
            a, b, key = self.make(), self.make(), route_key("r", uuid4().hex, "local")
            a.report(key, "failed", "x")
            self.assertEqual(b.acquire(key, "p"), "open")
            b.report(key, "failed", "x")
            self.assertIsNone(a.acquire(key, "p"))
            sleep(.2)
            self.assertEqual((a.acquire(key, "p1"), b.acquire(key, "p2")), ("probe", None))
            a.report(key, "failed", "p1")
            self.assertIsNone(b.acquire(key, "p2"))
            sleep(.2)
            self.assertEqual(b.acquire(key, "p2"), "probe")
            b.report(key, "ok", "p2")
            self.assertEqual((a.acquire(key, "p3"), b.acquire(key, "p4")), ("open", "open"))

    def test_retry_after_starts_the_cooldown_at_once(self):
        a, key = self.make(), route_key("r", uuid4().hex, "local")
        a.report(key, "failed", "x", 5)
        self.assertIsNone(a.acquire(key, "p"))


class LocalCooldownTests(CooldownRules, unittest.TestCase):
    shared = None

    def setUp(self):
        self.shared = LocalHealth()

    def make(self):
        return self.shared


@unittest.skipUnless(REDIS_PORT, "needs a disposable Redis (RAG_TEST_REDIS_PORT)")
class RedisCooldownTests(CooldownRules, unittest.TestCase):
    def client(self, port=None):
        import redis
        from redis.backoff import NoBackoff
        from redis.retry import Retry
        return redis.Redis(port=int(port or REDIS_PORT), socket_connect_timeout=.2, socket_timeout=.5,
                           retry=Retry(NoBackoff(), 0))

    def make(self, port=None):
        return SharedHealth(self.client(port))

    def test_only_one_of_many_workers_probes(self):
        key, results = route_key("r", uuid4().hex, "local"), []
        self.make().report(key, "failed", "x", .1)
        sleep(.15)
        workers = [threading.Thread(target=lambda n=n: results.append(self.make().acquire(key, str(n)))) for n in range(12)]
        [w.start() for w in workers]
        [w.join() for w in workers]
        self.assertEqual((results.count("probe"), results.count(None)), (1, 11))

    def test_state_expires_and_keys_hold_no_names(self):
        key = route_key("small", "secret-model-name", "cloud", "team-label")
        self.make().report(key, "failed", "x")
        self.assertTrue(0 < self.client().pttl(key) <= route_health.KEEP * 1000)
        self.assertNotIn("secret", key)
        self.assertNotIn("team", key)
        self.client().delete(key)

    def test_outage_falls_back_then_recovers(self):
        health, key = self.make(9), route_key("r", uuid4().hex, "local")
        with self.assertLogs("knowledge.route_health", "WARNING"):
            self.assertEqual(health.acquire(key, "p"), "open")
        health.report(key, "failed", "x")
        health.report(key, "failed", "x")
        self.assertIsNone(health.acquire(key, "p"))   # Still protected inside this process.
        health.client, health.offline_until = self.client(), 0
        self.assertEqual(health.acquire(key, "p"), "open")  # Shared state is used again.
