import json
import tempfile
import unittest
from unittest.mock import patch

from . import entailment
from .entailment import Verifier, consistent
from .entailment_cases import CASES
from .management.commands.calibrate_entailment import measure


class EntailmentTests(unittest.TestCase):
    def test_facts_the_model_cannot_overrule(self):
        yes = Verifier(lambda p: "supported")
        for claim in ("SKU-42 costs SGD 130.", "SKU-77 costs SGD 125.", "SKU-42 does not cost SGD 125."):
            self.assertEqual(yes.check(claim, "SKU-42 costs SGD 125."), "insufficient", claim)
        self.assertTrue(consistent("The price of SKU-42 is SGD 1,250.", "SKU-42 costs SGD 1250."))

    def test_unclear_or_failed_replies_are_insufficient(self):
        def fail(_):
            raise RuntimeError
        for reply in (lambda p: "", lambda p: "Yes!", lambda p: "I think supported", fail):
            self.assertEqual(Verifier(reply).check("It is blue.", "It is blue."), "insufficient")
        self.assertEqual(Verifier(lambda p: "Contradicted.").check("It is blue.", "It is red."), "contradicted")

    def test_off_by_default_and_until_calibrated(self):
        with patch.dict("os.environ", RAG_ENTAILMENT_MODEL=""):
            self.assertIsNone(entailment.load("u"))
        with patch.dict("os.environ", RAG_ENTAILMENT_MODEL="never-measured"):
            self.assertIsNone(entailment.load("u"))

    def test_calibration_gate(self):
        for precision, cases, usable in ((.99, 48, True), (.9, 48, False), (1, 5, False)):
            with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
                json.dump(dict(models=dict(m=dict(cases=cases, supported_precision=precision))), file); file.flush()
                with patch.dict("os.environ", RAG_ENTAILMENT_MODEL="m", RAG_ENTAILMENT_CALIBRATION=file.name):
                    self.assertEqual(entailment.load("u") is not None, usable)

    def test_measurement_counts_wrong_acceptances(self):
        result = measure(Verifier(lambda p: "supported"))
        self.assertEqual((result["cases"], len(CASES)), (48, 48))
        self.assertLess(result["supported_precision"], .95)
        self.assertTrue(result["wrongly_accepted"])
        self.assertEqual(measure(Verifier(lambda p: "no"))["supported_precision"], 0)
