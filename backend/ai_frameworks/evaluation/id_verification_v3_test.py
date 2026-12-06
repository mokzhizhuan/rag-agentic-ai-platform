from unittest import (
    TestCase,
    IsolatedAsyncioTestCase,
)

from unittest.mock import AsyncMock

from pydantic import ValidationError

from .claim_identity import build_claim_map

from .guarded_metrics import EvaluationValidationError

from .id_verification_v3 import (
    VERIFICATION_PROFILE,
    SingleEntailmentOutput,
    build_entailment_prompt,
    validate_entailment_output,
    verify_claims_by_id_v3,
)


EVIDENCE = "Device A encrypts files."


def make_output(
    relation="entailed",
    quotes=None,
    claim_id="C001",
    reason="Evidence-based explanation.",
):

    if quotes is None:
        quotes = [EVIDENCE]

    return {
        "verdicts": [{
            "claim_id": claim_id,
            "relation": relation,
            "evidence_quotes": quotes,
            "reason": reason,
        }]
    }


class EntailmentValidationTests(TestCase):

    def setUp(self):

        self.claim_map = build_claim_map(
            ["Device A provides file encryption."]
        )

    def validate(self, output):

        return validate_entailment_output(
            self.claim_map,
            EVIDENCE,
            output,
        )[0]

    def test_entailed_maps_to_one(self):

        result = self.validate(make_output())

        self.assertEqual(result["verdict"], 1)

    def test_contradicted_maps_to_zero(self):

        result = self.validate(
            make_output("contradicted")
        )

        self.assertEqual(result["verdict"], 0)

    def test_insufficient_maps_to_zero(self):

        result = self.validate(
            make_output("insufficient", [])
        )

        self.assertEqual(result["verdict"], 0)

    def test_insufficient_with_quote(self):

        result = self.validate(
            make_output("insufficient")
        )

        self.assertEqual(result["verdict"], 0)

    def test_unknown_claim_id(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(claim_id="C999")
            )

    def test_missing_entailed_quote(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output("entailed", [])
            )

    def test_missing_contradicted_quote(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output("contradicted", [])
            )

    def test_fabricated_quote(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(quotes=[
                    "Device A compresses files."
                ])
            )

    def test_paraphrased_quote_rejected(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(quotes=[
                    "Device A provides file encryption."
                ])
            )

    def test_blank_quote(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(quotes=[" "])
            )

    def test_duplicate_quote(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(quotes=[EVIDENCE, EVIDENCE])
            )

    def test_blank_reason(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(reason=" ")
            )

    def test_invalid_relation(self):

        with self.assertRaises(ValidationError):

            self.validate(
                make_output(relation="supported")
            )

    def test_unexpected_binary_verdict(self):

        output = make_output()

        output["verdicts"][0]["verdict"] = 1

        with self.assertRaises(ValidationError):
            self.validate(output)

    def test_missing_verdict(self):

        with self.assertRaises(ValidationError):
            self.validate({"verdicts": []})

    def test_extra_verdict(self):

        output = make_output()

        output["verdicts"].append(
            output["verdicts"][0].copy()
        )

        with self.assertRaises(ValidationError):
            self.validate(output)

    def test_original_claim_preserved(self):

        result = self.validate(make_output())

        self.assertEqual(
            result["statement"],
            self.claim_map["C001"],
        )

    def test_profile(self):

        result = self.validate(make_output())

        self.assertEqual(
            result["verification_profile"],
            VERIFICATION_PROFILE,
        )

    def test_expected_labels_not_in_payload(self):

        prompt = build_entailment_prompt(
            self.claim_map,
            EVIDENCE,
        )

        self.assertNotIn(
            "expected_verdict",
            prompt,
        )

    def test_multiple_claims_rejected(self):

        claim_map = build_claim_map(
            ["First claim.", "Second claim."]
        )

        with self.assertRaises(ValueError):

            build_entailment_prompt(
                claim_map,
                EVIDENCE,
            )


class EntailmentAsyncTests(IsolatedAsyncioTestCase):

    async def test_successful_inference(self):

        llm = AsyncMock()

        llm.agenerate.return_value = (
            SingleEntailmentOutput.model_validate(
                make_output()
            )
        )

        result = await verify_claims_by_id_v3(
            llm,
            ["Device A encrypts files."],
            EVIDENCE,
        )

        self.assertEqual(
            result[0]["verdict"],
            1,
        )

        llm.agenerate.assert_awaited_once()

    async def test_empty_claims_no_inference(self):

        llm = AsyncMock()

        result = await verify_claims_by_id_v3(
            llm,
            [],
            EVIDENCE,
        )

        self.assertEqual(result, [])

        llm.agenerate.assert_not_awaited()

    async def test_invalid_quote_propagates(self):

        llm = AsyncMock()

        llm.agenerate.return_value = (
            SingleEntailmentOutput.model_validate(
                make_output(quotes=["Invented evidence."])
            )
        )

        with self.assertRaises(EvaluationValidationError):

            await verify_claims_by_id_v3(
                llm,
                ["Device A encrypts files."],
                EVIDENCE,
            )

    async def test_multiple_claims_no_inference(self):

        llm = AsyncMock()

        with self.assertRaises(ValueError):

            await verify_claims_by_id_v3(
                llm,
                ["First claim.", "Second claim."],
                EVIDENCE,
            )

        llm.agenerate.assert_not_awaited()
