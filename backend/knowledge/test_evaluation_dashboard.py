import copy
import json
import math
import unittest
from . import evaluation_dashboard as d


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(d.report(d.offline, "synthetic"))

    def test_duplicate(self):
        result = d.score(["enA", "enB"], ["bench-en-0.txt", "bench-en-1.txt"], 2)
        self.assertEqual(result[:3], (.5, .5, 1))
        self.assertAlmostEqual(result[3], 1/(1+1/math.log2(3)))

    def test_second(self):
        self.assertEqual(d.score(["enB"], ["bench-en-0.txt", "bench-en-2.txt"], 2)[2], .5)

    def test_empty(self):
        self.assertEqual(d.score(["enB"], [], 2), (0, 0, 0, 0))

    def test_precision(self):
        self.assertEqual(d.score(["enB"], ["bench-en-2.txt"], 2)[1], .5)

    def test_regression(self):
        current = copy.deepcopy(self.data)
        for row in current["details"]:
            row["advanced"]["files"] = []
        self.assertTrue(d.regressions(current, self.data))
        self.assertFalse(d.regressions(self.data, self.data))

    def test_incompatible(self):
        with self.assertRaises(ValueError):
            d.regressions(dict(self.data, source="live"), self.data)

    def test_escape(self):
        html = d.render(dict(self.data, source="<script>"))
        self.assertNotIn("<script>", html)
        self.assertIn("CROSS", html)

    def test_events(self):
        events = []
        d.observe("local", lambda *_: ("secret", 4, 3), events.append)("private", 8)
        self.assertNotIn("secret", str(events))
        self.assertNotIn("private", str(events))
        self.assertEqual(list(d.providers(events))[0][-2:], (4, 3))

    def test_failure(self):
        events = []
        def fail(*args):
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            d.observe("local", fail, events.append)("prompt", 1)
        self.assertFalse(events[0]["ok"])

    def test_p95(self):
        events = [dict(route="a", ok=False, ms=i) for i in range(1, 21)]
        self.assertEqual(list(d.providers(events))[0][3], "19.0")
