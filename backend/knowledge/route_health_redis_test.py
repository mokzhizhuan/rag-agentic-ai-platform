"""Shared cooldowns on a real Redis. Set RAG_TEST_REDIS=host:port; CI uses the project's own cache service."""
import os
import threading
import unittest
from time import sleep
from uuid import uuid4

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from . import route_health
from .route_health import SharedHealth, route_key
from .route_reliability_integration_test import CooldownRules


class RedisCooldownTests(CooldownRules, unittest.TestCase):
    def client(self, port=None):
        host, _, usual = os.environ["RAG_TEST_REDIS"].partition(":")
        return redis.Redis(host=host, port=int(port or usual), socket_connect_timeout=.2, socket_timeout=.5,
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
