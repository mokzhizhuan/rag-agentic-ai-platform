
import os
import asyncio
import math
import json

from time import perf_counter

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .dataset import SMOKE_TEST_CASES

from .validation_dataset import (
    VALIDATION_TEST_CASES,
)


EXPECTED_RESULTS = {

    "E01-correct": {
        "faithfulness": 1.0,
        "factual_correctness": 1.0,
    },

    "E02-unsupported": {
        "faithfulness": 0.0,
        "factual_correctness": 0.0,
    },

    "E03-refusal": {
        "faithfulness": "undefined",
        "factual_correctness": 0.0,
    },

    "E04-paraphrase": {
        "faithfulness": 1.0,
        "factual_correctness": 1.0,
    },

    "E05-partial": {
        "faithfulness": 0.5,
        "factual_correctness": 0.5,
    },

    "E06-contradiction": {
        "faithfulness": 0.0,
        "factual_correctness": 0.0,
    },

    "E07-incomplete": {
        "faithfulness": 1.0,
        "factual_correctness": 0.67,
    },

    "V01-incorrect-number": {
        "faithfulness": 0.0,
        "factual_correctness": 0.0,
    },

    "V02-negation": {
        "faithfulness": 0.0,
        "factual_correctness": 0.0,
    },

    "V03-mixed-claims": {
        "faithfulness": 2 / 3,
        "factual_correctness": 0.8,
    },

    "V04-multiple-contexts": {
        "faithfulness": 1.0,
        "factual_correctness": 1.0,
    },

    "V05-valid-refusal": {
        "faithfulness": "undefined",
        "factual_correctness": "not_applicable",
    },

    "V06-incomplete-answer": {
        "faithfulness": 1.0,
        "factual_correctness": 0.5,
    },
}


SCORE_TOLERANCE = 0.01


def select_cases(dataset_name):

    if dataset_name == "development":

        return SMOKE_TEST_CASES

    if dataset_name == "validation":

        return VALIDATION_TEST_CASES

    if dataset_name == "all":

        return (
            SMOKE_TEST_CASES
            + VALIDATION_TEST_CASES
        )

    raise ValueError(
        "Unsupported evaluation dataset."
    )


def matches_expected(
    status,
    score,
    expected,
):

    if expected == "undefined":

        return status == "undefined"

    if expected == "not_applicable":

        return None

    if status != "success":

        return False

    return math.isclose(
        score,
        expected,
        rel_tol=0.0,
        abs_tol=SCORE_TOLERANCE,
    )


async def evaluate_cases():

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"

    os.environ["LANGSMITH_TRACING"] = "false"

    os.environ["LANGCHAIN_TRACING_V2"] = "false"

    os.environ["RAG_LANGSMITH_ENABLED"] = "false"

    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if (
        OLLAMA_BASE_URL.rstrip("/")
        != "http://host.docker.internal:11434/v1"
    ):

        raise RuntimeError(
            "Evaluation requires local Ollama."
        )

    import instructor

    from openai import AsyncOpenAI

    from ragas.llms import llm_factory

    from .answer_metrics import (
        build_answer_metrics,
        SUPPORTED_ANSWER_PROFILES,
    )

    from .evaluation_retry import (
        evaluate_with_retry,
    )

    profile = os.getenv(
        "RAG_ANSWER_METRIC_PROFILE",
        "local-unified-v2",
    )

    dataset_name = os.getenv(
        "RAG_EVALUATION_DATASET",
        "development",
    )

    retry_enabled = (
        os.getenv(
            "RAG_EVALUATION_RETRY",
            "false",
        ).lower() == "true"
    )

    max_attempts = 2 if retry_enabled else 1

    if profile not in SUPPORTED_ANSWER_PROFILES:

        raise ValueError(
            "Unsupported evaluation profile."
        )

    cases = select_cases(
        dataset_name
    )

    case_ids = [
        case["id"]
        for case in cases
    ]

    if len(case_ids) != len(set(case_ids)):

        raise ValueError(
            "Duplicate evaluation case IDs."
        )

    for case_id in case_ids:

        if case_id not in EXPECTED_RESULTS:

            raise ValueError(
                f"Missing expected results: {case_id}"
            )

    counts = {
        "success": 0,
        "failed": 0,
        "undefined": 0,
        "not_applicable": 0,
        "matched": 0,
        "mismatched": 0,
    }

    total_duration = 0.0

    print("Provider: Ollama", flush=True)
    print("Judge:", JUDGE_MODEL, flush=True)
    print("Metric profile:", profile, flush=True)
    print("Dataset:", dataset_name, flush=True)
    print("Cases:", len(cases), flush=True)
    print("Retry enabled:", retry_enabled, flush=True)
    print("Maximum attempts:", max_attempts, flush=True)
    print("Score tolerance:", SCORE_TOLERANCE, flush=True)

    async with AsyncOpenAI(
        api_key="ollama",
        base_url=OLLAMA_BASE_URL,
        timeout=EVALUATION_TIMEOUT,
        max_retries=0,
    ) as client:

        judge = llm_factory(
            JUDGE_MODEL,
            provider="openai",
            client=client,
            adapter="instructor",
            mode=instructor.Mode.JSON_SCHEMA,
            temperature=0.0,
        )

        metrics = build_answer_metrics(
            judge,
            profile=profile,
        )

        for case in cases:

            print("\n" + "=" * 60)
            print("Case:", case["id"])
            print("Answer:", case["response"])

            metric_arguments = {

                "faithfulness": {
                    "user_input": case["user_input"],
                    "response": case["response"],
                    "retrieved_contexts":
                        case["retrieved_contexts"],
                },

                "factual_correctness": {
                    "response": case["response"],
                    "reference": case["reference"],
                },
            }

            for name, arguments in metric_arguments.items():

                expected = EXPECTED_RESULTS[
                    case["id"]
                ][name]

                record = {

                    "case_id": case["id"],

                    "dataset": (
                        "development"
                        if case["id"].startswith("E")
                        else "validation"
                    ),

                    "metric": name,

                    "metric_profile": profile,

                    "judge_model": JUDGE_MODEL,

                    "expected_score": expected,

                    "score": None,

                    "status": "pending",

                    "matches_expected": None,

                    "retry_policy": (
                        "structural-once-v1"
                        if retry_enabled
                        else "disabled"
                    ),

                    "attempts": 0,

                    "validation_failures": 0,

                    "recovered": False,

                    "attempt_errors": [],
                }

                start = perf_counter()

                try:

                    if expected == "not_applicable":

                        record["status"] = (
                            "not_applicable"
                        )

                        record["reason"] = (
                            "Valid refusal due to "
                            "missing retrieved evidence."
                        )

                    else:

                        result = await evaluate_with_retry(
                            metric=metrics[name],
                            arguments=arguments,
                            result_data=record,
                            timeout=EVALUATION_TIMEOUT,
                            max_attempts=max_attempts,
                        )

                        score = float(result.value)

                        if math.isnan(score):

                            record["status"] = (
                                "undefined"
                            )

                        elif (
                            not math.isfinite(score)
                            or not 0 <= score <= 1
                        ):

                            raise ValueError(
                                "Invalid evaluation score."
                            )

                        else:

                            record["score"] = score

                            record["status"] = (
                                "success"
                            )

                except Exception as exc:

                    record["score"] = None

                    record["status"] = "failed"

                    record["error_type"] = (
                        type(exc).__name__
                    )

                    print(
                        "Evaluation error:",
                        type(exc).__name__,
                        flush=True,
                    )

                    if (
                        os.getenv("RAG_EVALUATION_DEBUG")
                        == "true"
                    ):

                        import traceback

                        traceback.print_exc()

                finally:

                    record["duration_seconds"] = round(
                        perf_counter() - start,
                        3,
                    )

                    total_duration += (
                        record["duration_seconds"]
                    )

                    record["matches_expected"] = (
                        matches_expected(
                            status=record["status"],
                            score=record["score"],
                            expected=expected,
                        )
                    )

                    counts[record["status"]] += 1

                    if record["matches_expected"] is True:

                        counts["matched"] += 1

                    elif record["matches_expected"] is False:

                        counts["mismatched"] += 1

                    print("Metric:", name)

                    print(
                        "Expected:",
                        expected,
                    )

                    print(
                        "Actual:",
                        record["score"],
                    )

                    print(
                        "Status:",
                        record["status"],
                    )

                    print(
                        "Matches expected:",
                        record["matches_expected"],
                    )

                    print(
                        "Duration:",
                        record["duration_seconds"],
                    )

                    print(
                        "REGRESSION_JSON:",
                        json.dumps(
                            record,
                            ensure_ascii=True,
                            allow_nan=False,
                        ),
                        flush=True,
                    )

    total = len(cases) * 2

    completed = (
        counts["success"]
        + counts["undefined"]
    )

    applicable = (
        total
        - counts["not_applicable"]
    )

    assert (
        completed
        + counts["failed"]
        + counts["not_applicable"]
        == total
    )

    assert (
        counts["matched"]
        + counts["mismatched"]
        == applicable
    )

    summary = {

        "metric_profile": profile,

        "dataset": dataset_name,

        "judge_model": JUDGE_MODEL,

        "cases": len(cases),

        "total_records": total,

        "applicable_metrics": applicable,

        "successful": counts["success"],

        "undefined": counts["undefined"],

        "failed": counts["failed"],

        "not_applicable": counts["not_applicable"],

        "matched": counts["matched"],

        "mismatched": counts["mismatched"],

        "execution_reliability": (
            completed / applicable
            if applicable
            else None
        ),

        "expected_outcome_agreement": (
            counts["matched"] / applicable
            if applicable
            else None
        ),

        "duration_seconds": round(
            total_duration,
            3,
        ),
    }

    print("\n" + "=" * 60)
    print("REGRESSION SUMMARY")

    for key, value in summary.items():

        print(f"{key}: {value}")

    print(
        "REGRESSION_SUMMARY_JSON:",
        json.dumps(
            summary,
            allow_nan=False,
        ),
        flush=True,
    )


def run_smoke_test():

    asyncio.run(
        evaluate_cases()
    )
