"""Experimental claim order sensitivity calibration."""

from unittest.mock import patch

from . import judge_calibration_batch_runner as baseline


REVERSED_BATCH_PROFILE = "case-grouped-reversed-v1"

ORIGINAL_BUILD_BATCHES = baseline.build_batches


def build_reversed_batches():

    original = ORIGINAL_BUILD_BATCHES()

    reversed_batches = [
        (case_id, list(reversed(fixtures)))
        for case_id, fixtures in original
    ]

    if len(reversed_batches) != 9:
        raise ValueError("Expected nine batches.")

    if sum(
        len(fixtures)
        for _, fixtures in reversed_batches
    ) != 30:
        raise ValueError("Expected 30 claims.")

    for original_batch, reversed_batch in zip(
        original,
        reversed_batches,
    ):

        original_case, original_fixtures = original_batch

        reversed_case, reversed_fixtures = reversed_batch

        if original_case != reversed_case:
            raise ValueError("Batch identity changed.")

        if original_fixtures != list(
            reversed(reversed_fixtures)
        ):
            raise ValueError("Claim identity changed.")

    return reversed_batches


def run_reversed_batch_calibration(file_path):

    with patch.object(
        baseline,
        "build_batches",
        build_reversed_batches,
    ), patch.object(
        baseline,
        "BATCH_PROFILE",
        REVERSED_BATCH_PROFILE,
    ):

        baseline.run_batch_calibration(file_path)
