
import asyncio

from types import SimpleNamespace

from .evaluation_retry import (
    evaluate_with_retry,
)

from .guarded_metrics import (
    EvaluationValidationError,
)


class MockMetric:

    def __init__(self, outcomes):

        self.outcomes = iter(outcomes)
        self.calls = 0

    async def ascore(self, **kwargs):

        self.calls += 1

        outcome = next(self.outcomes)

        if isinstance(outcome, Exception):
            raise outcome

        return SimpleNamespace(
            value=outcome
        )


async def test_retry_policy():

    cases = [
        (
            "T01-first-attempt-success",
            [1.0],
            2,
            1.0,
            None,
            1,
            0,
            False,
        ),
        (
            "T02-structural-recovery",
            [
                EvaluationValidationError(
                    "Statement substitution"
                ),
                1.0,
            ],
            2,
            1.0,
            None,
            2,
            1,
            True,
        ),
        (
            "T03-retry-exhausted",
            [
                EvaluationValidationError(
                    "Statement substitution"
                ),
                EvaluationValidationError(
                    "Statement count mismatch"
                ),
            ],
            2,
            None,
            EvaluationValidationError,
            2,
            2,
            False,
        ),
        (
            "T04-valid-low-score",
            [0.0],
            2,
            0.0,
            None,
            1,
            0,
            False,
        ),
        (
            "T05-python-error",
            [
                NameError(
                    "Undefined variable"
                ),
            ],
            2,
            None,
            NameError,
            1,
            0,
            False,
        ),
        (
            "T06-retry-disabled",
            [
                EvaluationValidationError(
                    "Statement substitution"
                ),
            ],
            1,
            None,
            EvaluationValidationError,
            1,
            1,
            False,
        ),
        (
            "T07-recovered-low-score",
            [
                EvaluationValidationError(
                    "Statement substitution"
                ),
                0.0,
            ],
            2,
            0.0,
            None,
            2,
            1,
            True,
        ),
    ]

    passed = 0

    for (
        case_id,
        outcomes,
        max_attempts,
        expected_score,
        expected_error,
        expected_calls,
        expected_failures,
        expected_recovered,
    ) in cases:

        print("\n" + "=" * 60)
        print("Test:", case_id)

        metric = MockMetric(outcomes)
        metadata = {}

        score = None
        actual_error = None

        try:

            result = await evaluate_with_retry(
                metric=metric,
                arguments={},
                result_data=metadata,
                timeout=5,
                max_attempts=max_attempts,
            )

            score = result.value

        except Exception as exc:

            actual_error = type(exc)

        assert score == expected_score

        assert actual_error == expected_error

        assert metric.calls == expected_calls

        assert (
            metadata["attempts"]
            == expected_calls
        )

        assert (
            metadata["validation_failures"]
            == expected_failures
        )

        assert (
            metadata["recovered"]
            == expected_recovered
        )

        assert (
            len(metadata["attempt_errors"])
            == expected_failures
        )

        print("Score:", score)
        print("Metadata:", metadata)
        print("PASS")

        passed += 1

    print("\n" + "=" * 60)
    print("RETRY VALIDATION SUMMARY")
    print("Passed:", passed)
    print("Total:", len(cases))


def run_retry_validation():

    asyncio.run(
        test_retry_policy()
    )
