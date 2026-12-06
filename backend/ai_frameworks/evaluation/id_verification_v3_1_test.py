import json

from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from pydantic import ValidationError

from .claim_identity import build_claim_map

from .guarded_metrics import EvaluationValidationError

from .evidence_identity import build_evidence_map

from .id_verification_v3_1 import (
    VERIFICATION_PROFILE,
    SingleEvidenceEntailmentOutput,
    build_evidence_entailment_prompt,
    validate_evidence_entailment_output,
    verify_claims_by_id_v3_1,
)


EVIDENCE = (
    "Device A encrypts files.\n\n"
    "Device B stores records."
)

CLAIM = "Device A provides file encryption."


def make_output(
    relation="entailed",
    ids=None,
    claim_id="C001",
    reason="Evidence-based explanation.",
):

    if ids is None:
        ids = ["E001"]

    return {
        "verdicts": [{
            "claim_id": claim_id,
            "relation": relation,
            "evidence_ids": ids,
            "reason": reason,
        }]
    }


class EvidenceEntailmentTests(TestCase):

    def setUp(self):

        self.claim_map = build_claim_map([CLAIM])

        self.evidence_map = build_evidence_map(
            EVIDENCE
        )

    def validate(self, output):

        return validate_evidence_entailment_output(
            self.claim_map,
            self.evidence_map,
            output,
        )[0]

    def test_entailed_mapping(self):

        result = self.validate(make_output())

        self.assertEqual(result["verdict"], 1)

    def test_contradicted_mapping(self):

        result = self.validate(
            make_output("contradicted")
        )

        self.assertEqual(result["verdict"], 0)

    def test_insufficient_mapping(self):

        result = self.validate(
            make_output("insufficient", [])
        )

        self.assertEqual(result["verdict"], 0)

    def test_insufficient_with_evidence(self):

        result = self.validate(
            make_output("insufficient")
        )

        self.assertEqual(result["verdict"], 0)

    def test_original_claim_preserved(self):

        result = self.validate(make_output())

        self.assertEqual(
            result["statement"], CLAIM
        )

    def test_original_evidence_resolved(self):

        result = self.validate(make_output())

        self.assertEqual(
            result["evidence_quotes"],
            ["Device A encrypts files."],
        )

    def test_multiple_evidence_ids(self):

        result = self.validate(
            make_output(ids=["E002", "E001"])
        )

        self.assertEqual(
            result["evidence_quotes"],
            [
                "Device B stores records.",
                "Device A encrypts files.",
            ],
        )

    def test_unknown_claim_id(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(claim_id="C999")
            )

    def test_unknown_evidence_id(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(ids=["E999"])
            )

    def test_duplicate_evidence_id(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output(ids=["E001", "E001"])
            )

    def test_missing_entailed_evidence(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output("entailed", [])
            )

    def test_missing_contradicted_evidence(self):

        with self.assertRaises(EvaluationValidationError):

            self.validate(
                make_output("contradicted", [])
            )

    def test_numeric_evidence_id_rejected(self):

        with self.assertRaises(ValidationError):

            self.validate(
                make_output(ids=[1])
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

    def test_extra_quote_field_rejected(self):

        output = make_output()

        output["verdicts"][0]["evidence_quotes"] = [
            "Invented text."
        ]

        with self.assertRaises(ValidationError):

            self.validate(output)

    def test_extra_binary_verdict_rejected(self):

        output = make_output()

        output["verdicts"][0]["verdict"] = 1

        with self.assertRaises(ValidationError):

            self.validate(output)

    def test_missing_verdict_rejected(self):

        with self.assertRaises(ValidationError):

            self.validate({"verdicts": []})

    def test_extra_verdict_rejected(self):

        output = make_output()

        output["verdicts"].append(
            output["verdicts"][0].copy()
        )

        with self.assertRaises(ValidationError):

            self.validate(output)

    def test_all_evidence_in_prompt(self):

        prompt = build_evidence_entailment_prompt(
            self.claim_map,
            self.evidence_map,
        )

        payload = json.loads(
            prompt.split(
                "\n\nINPUT DATA:\n", 1
            )[1]
        )

        reconstructed = {
            item["evidence_id"]: item["text"]
            for item in payload["evidence"]
        }

        self.assertEqual(
            reconstructed,
            self.evidence_map,
        )

    def test_no_expected_labels_in_payload(self):

        prompt = build_evidence_entailment_prompt(
            self.claim_map,
            self.evidence_map,
        )

        self.assertNotIn(
            "expected_verdict",
            prompt,
        )

    def test_request_local_evidence_mapping(self):

        reversed_map = build_evidence_map(
            "Device B stores records.\n\n"
            "Device A encrypts files."
        )

        result = validate_evidence_entailment_output(
            self.claim_map,
            reversed_map,
            make_output(ids=["E002"]),
        )[0]

        self.assertEqual(
            result["evidence_quotes"],
            ["Device A encrypts files."],
        )

    def test_profile(self):

        result = self.validate(make_output())

        self.assertEqual(
            result["verification_profile"],
            VERIFICATION_PROFILE,
        )

    def test_inputs_unchanged(self):

        before = self.evidence_map.copy()

        self.validate(make_output())

        self.assertEqual(
            self.evidence_map,
            before,
        )


class EvidenceEntailmentAsyncTests(
    IsolatedAsyncioTestCase
):

    async def test_successful_inference(self):

        llm = AsyncMock()

        llm.agenerate.return_value = (
            SingleEvidenceEntailmentOutput.model_validate(
                make_output()
            )
        )

        result = await verify_claims_by_id_v3_1(
            llm,
            [CLAIM],
            EVIDENCE,
        )

        self.assertEqual(result[0]["verdict"], 1)

        self.assertEqual(
            result[0]["evidence_ids"],
            ["E001"],
        )

        llm.agenerate.assert_awaited_once()

    async def test_empty_claims(self):

        llm = AsyncMock()

        result = await verify_claims_by_id_v3_1(
            llm, [], EVIDENCE
        )

        self.assertEqual(result, [])

        llm.agenerate.assert_not_awaited()

    async def test_multiple_claims_rejected(self):

        llm = AsyncMock()

        with self.assertRaises(ValueError):

            await verify_claims_by_id_v3_1(
                llm,
                ["First claim.", "Second claim."],
                EVIDENCE,
            )

        llm.agenerate.assert_not_awaited()

    async def test_invalid_evidence_id_propagates(self):

        llm = AsyncMock()

        llm.agenerate.return_value = (
            SingleEvidenceEntailmentOutput.model_validate(
                make_output(ids=["E999"])
            )
        )

        with self.assertRaises(EvaluationValidationError):

            await verify_claims_by_id_v3_1(
                llm,
                [CLAIM],
                EVIDENCE,
            )
