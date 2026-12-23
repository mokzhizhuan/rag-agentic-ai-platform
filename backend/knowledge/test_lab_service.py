import unittest
from unittest.mock import patch
from . import lab_service as lab


class LabTests(unittest.TestCase):
    def test_metrics(self):
        data = lab.evaluate({"k": 2}, "u")["metrics"]
        self.assertEqual(len(data), 5)
        self.assertAlmostEqual(data["all"]["advanced"]["Recall"], 16/26)

    def test_options(self):
        for payload in ({"k": True}, {"k": 3}, {"k": 1, "owner": "x"},
                        {"question": "test", "ids": [1], "save_note": "x"}):
            with self.assertRaises(ValueError):
                lab.evaluate(payload, "u")

    def test_scope(self):
        for ids in ([], [True], [1, 1], None, list(range(1, 10))):
            with self.assertRaises(ValueError):
                lab.evaluate({"ids": ids, "question": "hello"}, "u")

    def test_identity(self):
        with self.assertRaises(ValueError):
            lab.evaluate({"k": 1}, " ")

    @patch.object(lab, "live")
    def test_forward(self, live):
        lab.evaluate({"ids": [2], "question": " hello "}, "u")
        live.assert_called_once_with("hello", "u", [2])
