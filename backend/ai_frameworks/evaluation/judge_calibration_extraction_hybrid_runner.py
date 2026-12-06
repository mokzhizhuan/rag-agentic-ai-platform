"""Experimental V5 extraction with conservative preprocessing."""

import json

from unittest.mock import patch

from . import judge_calibration_extraction_runner as baseline

from .answer_metrics import build_answer_metrics

from .evaluation_prompts_v5 import (
    configure_claim_decomposition_v5,
)

from .extraction_preprocessing import (
    preprocess_extraction_input,
    PREPROCESSING_PROFILE,
)

from .judge_calibration_synthetic import (
    load_synthetic_cases,
)


EXTRACTION_PROFILE = "claim-extraction-calibration-hybrid-v1"

ANSWER_PROFILE = (
    "local-unified-id-v2-extraction-v5-hybrid-v1"
)


class PreprocessedFaithfulness:

    """Calibration-only wrapper around existing claim extraction."""

    def __init__(self, faithfulness):

        self.faithfulness = faithfulness

    async def _create_statements(self, question, response):

        prepared = preprocess_extraction_input(response)

        print(
            "EXTRACTION_PREPROCESSING_JSON:",
            json.dumps({
                "profile": PREPROCESSING_PROFILE,
                "changed": prepared.changed,
                "original_characters": len(response),
                "prepared_characters": len(prepared.text),
            }),
            flush=True,
        )

        return await self.faithfulness._create_statements(
            question=question,
            response=prepared.text,
        )


def build_hybrid_metrics(judge, profile):

    if profile != ANSWER_PROFILE:
        raise ValueError("Unexpected hybrid answer profile.")

    metrics = build_answer_metrics(
        judge,
        profile="local-unified-id-v2",
    )

    correctness = metrics["factual_correctness"]

    configure_claim_decomposition_v5(correctness)

    faithfulness = metrics["faithfulness"]

    if faithfulness.claim_decomposer is not correctness:
        raise RuntimeError("Unexpected shared claim decomposer.")

    # Only the standalone calibration consumer receives
    # this wrapper. Production metric objects are unchanged.

    return {
        **metrics,
        "faithfulness": PreprocessedFaithfulness(
            faithfulness
        ),
    }


def run_hybrid_calibration(file_path=None, dataset="original"):

    if dataset not in ("original", "synthetic"):
        raise ValueError("Unsupported calibration dataset.")

    if dataset == "original" and not file_path:
        raise ValueError("Original capture file required.")

    loader = (
        load_synthetic_cases
        if dataset == "synthetic"
        else baseline.load_extraction_cases
    )

    print("Hybrid dataset:", dataset)
    print("Preprocessing profile:", PREPROCESSING_PROFILE)

    with patch.object(
        baseline,
        "build_answer_metrics",
        build_hybrid_metrics,
    ), patch.object(
        baseline,
        "EXTRACTION_PROFILE",
        EXTRACTION_PROFILE,
    ), patch.object(
        baseline,
        "ANSWER_PROFILE",
        ANSWER_PROFILE,
    ), patch.object(
        baseline,
        "load_extraction_cases",
        loader,
    ):

        baseline.run_extraction_calibration(file_path)
