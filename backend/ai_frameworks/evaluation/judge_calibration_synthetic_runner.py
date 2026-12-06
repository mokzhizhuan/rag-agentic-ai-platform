"""Run synthetic controls against existing extraction profiles."""

from unittest.mock import patch

from . import judge_calibration_extraction_runner as baseline

from . import judge_calibration_extraction_v4_runner as v4

from . import judge_calibration_extraction_v5_runner as v5

from .judge_calibration_synthetic import (
    SYNTHETIC_PROFILE,
    load_synthetic_cases,
)


def run_synthetic_calibration(version="v5"):

    fixtures = load_synthetic_cases()

    if len(fixtures) != 16:
        raise ValueError("Expected 16 synthetic fixtures.")

    if len({
        row["fixture_id"]
        for row in fixtures
    }) != len(fixtures):
        raise ValueError("Duplicate synthetic fixture ID.")

    version = version.lower()

    if version not in ("v3", "v4", "v5"):
        raise ValueError("Unsupported extraction version.")

    print("Synthetic fixture profile:", SYNTHETIC_PROFILE)
    print("Extraction version:", version)

    with patch.object(
        baseline,
        "load_extraction_cases",
        load_synthetic_cases,
    ):

        if version == "v3":

            baseline.run_extraction_calibration(None)

        elif version == "v4":

            v4.run_extraction_calibration_v4(None)

        else:

            v5.run_extraction_calibration_v5(None)
