"""Isolated V4 claim extraction calibration."""

from unittest.mock import patch

from . import judge_calibration_extraction_runner as baseline

from .answer_metrics import build_answer_metrics

from .evaluation_prompts_v4 import (
    configure_claim_decomposition_v4,
)


EXTRACTION_PROFILE_V4 = (
    "claim-extraction-calibration-v2"
)

EXPERIMENTAL_ANSWER_PROFILE = (
    "local-unified-id-v2-extraction-v4-experimental"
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

    configure_claim_decomposition_v4(correctness)

    faithfulness = metrics["faithfulness"]

    if faithfulness.claim_decomposer is not correctness:
        raise RuntimeError(
            "Unexpected shared claim decomposer."
        )

    return metrics


def run_extraction_calibration_v4(file_path):

    # This override is limited to the standalone
    # calibration process. Production metric profiles
    # and database records remain unchanged.

    with patch.object(
        baseline,
        "build_answer_metrics",
        build_experimental_metrics,
    ), patch.object(
        baseline,
        "EXTRACTION_PROFILE",
        EXTRACTION_PROFILE_V4,
    ), patch.object(
        baseline,
        "ANSWER_PROFILE",
        EXPERIMENTAL_ANSWER_PROFILE,
    ):

        baseline.run_extraction_calibration(
            file_path
        )
