
import asyncio

from .guarded_metrics import (
    EvaluationValidationError,
)


async def evaluate_with_retry(
    metric,
    arguments,
    result_data,
    timeout,
    max_attempts=2,
):

    if max_attempts not in (1, 2):
        raise ValueError(
            "Only one or two attempts are supported."
        )

    result_data["attempts"] = 0
    result_data["validation_failures"] = 0
    result_data["recovered"] = False
    result_data["attempt_errors"] = []

    for attempt in range(1, max_attempts + 1):

        result_data["attempts"] = attempt

        print(
            f"Evaluation attempt: "
            f"{attempt}/{max_attempts}",
            flush=True,
        )

        try:

            result = await asyncio.wait_for(
                metric.ascore(**arguments),
                timeout=timeout,
            )

            result_data["recovered"] = (
                attempt > 1
            )

            return result

        except EvaluationValidationError as exc:

            result_data["validation_failures"] += 1

            result_data["attempt_errors"].append({
                "attempt": attempt,
                "error_type": type(exc).__name__,
            })

            print(
                "Structural validation failed:",
                str(exc),
                flush=True,
            )

            if attempt == max_attempts:
                raise

            print(
                "Retrying evaluation once.",
                flush=True,
            )

    raise RuntimeError(
        "Evaluation retry loop ended unexpectedly."
    )
