"""Isolated V5 claim extraction calibration."""

from unittest.mock import patch

from . import judge_calibration_extraction_runner as baseline

from .answer_metrics import build_answer_metrics

from .evaluation_prompts_v5 import (
    configure_claim_decomposition_v5,
)


EXTRACTION_PROFILE_V5 = (
    "claim-extraction-calibration-v3"
)

EXPERIMENTAL_ANSWER_PROFILE = (
    "local-unified-id-v2-extraction-v5-experimental"
)


def build_experimental_metrics(judge, profile):

    if profile != EXPERIMENTAL_ANSWER_PROFILE:
        raise ValueError(
            "Unexpected experimental answer profile."
        )

    metrics = build_answer_metrics(
        judge,
        profile="local-unified-id-v2",
    )

    correctness = metrics["factual_correctness"]

    configure_claim_decomposition_v5(correctness)

    faithfulness = metrics["faithfulness"]

    if faithfulness.claim_decomposer is not correctness:
        raise RuntimeError(
            "Unexpected shared claim decomposer."
        )

    return metrics


def run_extraction_calibration_v5(file_path):

    with patch.object(
        baseline,
        "build_answer_metrics",
        build_experimental_metrics,
    ), patch.object(
        baseline,
        "EXTRACTION_PROFILE",
        EXTRACTION_PROFILE_V5,
    ), patch.object(
        baseline,
        "ANSWER_PROFILE",
        EXPERIMENTAL_ANSWER_PROFILE,
    ):

        baseline.run_extraction_calibration(
            file_path
        )
