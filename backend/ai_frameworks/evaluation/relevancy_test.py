
import os
import math
import json
import asyncio

from time import perf_counter

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EMBEDDING_MODEL,
    EVALUATION_TIMEOUT,
)

from .relevancy_dataset import (
    RELEVANCY_TEST_CASES,
)


STRICTNESS = 3

SCORE_TOLERANCE = 1e-6


async def evaluate_relevancy():

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"

    if (
        OLLAMA_BASE_URL.rstrip("/")
        != "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError(
            "Local Ollama endpoint required."
        )

    import instructor

    from openai import AsyncOpenAI

    from ragas.llms import llm_factory

    from ragas.embeddings.base import (
        embedding_factory,
    )

    from ragas.metrics.collections import (
        AnswerRelevancy,
    )

    scores = {}

    counts = {
        "success": 0,
        "failed": 0,
    }

    total_duration = 0.0

    print("Provider: Local Ollama")
    print("Judge:", JUDGE_MODEL)
    print("Embedding model:", EMBEDDING_MODEL)
    print("Strictness:", STRICTNESS)
    print("Cases:", len(RELEVANCY_TEST_CASES))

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

        embeddings = embedding_factory(
            "openai",
            model=EMBEDDING_MODEL,
            client=client,
            interface="modern",
        )

        metric = AnswerRelevancy(
            llm=judge,
            embeddings=embeddings,
            strictness=STRICTNESS,
        )

        print(
            "Metric initialized:",
            type(metric).__name__,
            flush=True,
        )

        for case in RELEVANCY_TEST_CASES:

            print("\n" + "=" * 60)
            print("Case:", case["id"])
            print("Question:", case["user_input"])
            print("Response:", case["response"])

            record = {

                "case_id": case["id"],

                "metric": "answer_relevancy",

                "metric_profile": "ragas-native-v1",

                "judge_model": JUDGE_MODEL,

                "embedding_model": EMBEDDING_MODEL,

                "strictness": STRICTNESS,

                "expected_behavior":
                    case["expected_behavior"],

                "score": None,

                "status": "pending",
            }

            start = perf_counter()

            try:

                result = await asyncio.wait_for(

                    metric.ascore(
                        user_input=case["user_input"],
                        response=case["response"],
                    ),

                    timeout=EVALUATION_TIMEOUT,
                )

                score = float(result.value)

                if not math.isfinite(score):

                    raise ValueError(
                        "Non-finite relevancy score."
                    )

                if not (
                    -1.0 - SCORE_TOLERANCE
                    <= score
                    <= 1.0 + SCORE_TOLERANCE
                ):

                    raise ValueError(
                        "Relevancy score outside "
                        "cosine similarity range."
                    )

                record["score"] = score

                record["status"] = "success"

                scores[case["id"]] = score

                print(
                    "Answer relevancy:",
                    f"{score:.6f}",
                )

            except Exception as exc:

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

                counts[record["status"]] += 1

                print("Status:", record["status"])

                print(
                    "RELEVANCY_JSON:",
                    json.dumps(
                        record,
                        ensure_ascii=True,
                        allow_nan=False,
                    ),
                    flush=True,
                )

    comparisons = {}

    pairs = [

        (
            "direct_above_unrelated",
            "A01-direct-answer",
            "A03-unrelated-answer",
        ),

        (
            "paraphrase_above_unrelated",
            "A02-paraphrase",
            "A03-unrelated-answer",
        ),

        (
            "direct_above_mixed",
            "A01-direct-answer",
            "A04-mixed-relevance",
        ),

        (
            "direct_above_refusal",
            "A01-direct-answer",
            "A05-false-refusal",
        ),
    ]

    for name, left, right in pairs:

        comparisons[name] = (

            scores[left] > scores[right]

            if left in scores and right in scores

            else None
        )

    refusal_score = scores.get(
        "A05-false-refusal"
    )

    comparisons["refusal_score_zero"] = (

        math.isclose(
            refusal_score,
            0.0,
            abs_tol=SCORE_TOLERANCE,
        )

        if refusal_score is not None

        else None
    )

    summary = {

        "metric": "answer_relevancy",

        "metric_profile": "ragas-native-v1",

        "judge_model": JUDGE_MODEL,

        "embedding_model": EMBEDDING_MODEL,

        "strictness": STRICTNESS,

        "successful": counts["success"],

        "failed": counts["failed"],

        "total": len(RELEVANCY_TEST_CASES),

        "duration_seconds": round(
            total_duration,
            3,
        ),

        "scores": scores,

        "comparisons": comparisons,
    }

    print("\n" + "=" * 60)
    print("ANSWER RELEVANCY SUMMARY")

    for key, value in summary.items():

        print(f"{key}: {value}")

    print(
        "RELEVANCY_SUMMARY_JSON:",
        json.dumps(
            summary,
            allow_nan=False,
        ),
        flush=True,
    )

    if counts["failed"]:

        raise RuntimeError(
            "One or more relevancy evaluations failed."
        )


def run_relevancy_test():

    asyncio.run(
        evaluate_relevancy()
    )
