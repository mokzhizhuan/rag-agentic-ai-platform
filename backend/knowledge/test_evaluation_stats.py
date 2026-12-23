import json
import unittest

from . import evaluation_stats as stats
from . import rerank_benchmark as benchmark


class StatisticsTests(unittest.TestCase):
    def test_interval_contains_mean_and_narrows_with_more_data(self):
        few, many = stats.interval([1, 0] * 10), stats.interval([1, 0] * 200)
        self.assertTrue(few[0] < .5 < few[1])
        self.assertLess(many[1] - many[0], few[1] - few[0])

    def test_identical_methods_are_not_different(self):
        self.assertEqual(stats.paired([1, 0, 1], [1, 0, 1]), dict(difference=0, wins=0, losses=0, p_value=1.0))

    def test_exact_sign_test(self):
        self.assertAlmostEqual(stats.paired([0]*5, [1]*5)["p_value"], 2/32)
        self.assertLess(stats.paired([0]*20, [1]*20)["p_value"], .001)

    def test_calibration(self):
        perfect = stats.calibration([.9]*10 + [.1]*10, [1]*9 + [0] + [1] + [0]*9)
        self.assertAlmostEqual(perfect["error"], 0)
        self.assertAlmostEqual(stats.calibration([.9]*10, [0]*10)["error"], .9)

    def test_threshold_separates_answerable_from_unknown(self):
        result = stats.abstention([.9, .8, .7, .3], [.2, .1])
        self.assertEqual(result["auroc"], 1)
        self.assertTrue(.2 < result["threshold"] <= .3)
        self.assertEqual(stats.abstention([.5], [.5])["auroc"], .5)

    def test_report_covers_every_language(self):
        data = benchmark.evaluate(benchmark.offline_similarity)
        report = stats.report(data)
        self.assertEqual(set(report["languages"]), {"en", "zh", "ja", "ko"})
        self.assertEqual(report["comparison"]["baseline"], "advanced")
        self.assertIsNone(report["cross_language"]["note"] if report["cross_language"]["recall_at_1"] else None)
        json.dumps(report, allow_nan=False)

    def test_gate_reports_only_real_regressions(self):
        data = benchmark.evaluate(benchmark.offline_similarity)
        self.assertEqual(stats.gate(data, data), [])
        worse = json.loads(json.dumps(data))
        for row in worse["details"]:
            if row["language"] == row["corpus"] == "ko":
                row["ranked"]["neural"] = []
        self.assertTrue(any("ko" in issue for issue in stats.gate(worse, data)))
        with self.assertRaises(ValueError):
            stats.gate(dict(data, source="other"), data)
