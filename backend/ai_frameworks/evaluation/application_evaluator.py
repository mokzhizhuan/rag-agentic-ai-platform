
import os
import json
import math
import asyncio
import hashlib

from pathlib import Path
from time import perf_counter

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EMBEDDING_MODEL,
    EVALUATION_TIMEOUT,
)
from .scope_metadata import (
    validate_capture_scope,
    scope_identity,
)

def load_capture_records(file_path):

    raw = Path(file_path).read_bytes()

    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        content = raw.decode("utf-16")
    else:
        content = raw.decode("utf-8-sig")

    records = []
    seen = set()

    for line in content.splitlines():

        if line.startswith("CAPTURE_FAILED:"):

            raise ValueError(
                "Capture log contains failed records."
            )

        if not line.startswith("CAPTURE_JSON:"):
            continue

        record = json.loads(
            line.split("CAPTURE_JSON:", 1)[1].strip()
        )

        if record.get("status") != "success":
            raise ValueError("Unsuccessful capture.")

        if record.get("context_capture_profile") != (
            "benchmark-passage-v1"
        ):
            raise ValueError(
                "Unsupported context capture profile."
            )

        contexts = record["retrieved_contexts"]

        if not isinstance(contexts, list):
            raise ValueError("Invalid context list.")

        if len(contexts) != len(record["sources"]):
            raise ValueError(
                "Context and source count mismatch."
            )

        if any(
            not isinstance(context, str)
            or not context.strip()
            or len(context) > 1200
            for context in contexts
        ):
            raise ValueError("Invalid context.")

        hashes = [
            hashlib.sha256(
                context.encode("utf-8")
            ).hexdigest()
            for context in contexts
        ]

        if hashes != record["context_sha256"]:
            raise ValueError(
                "Context fingerprint mismatch."
            )

        if sum(map(len, contexts)) != (
            record["context_characters"]
        ):
            raise ValueError(
                "Context character count mismatch."
            )
        metadata = validate_capture_scope(record)
        key = (
            record["case_id"],
            record["engine"],
            record["prompt_profile"],
            record["model"],
            record["top_k"],
            record["threshold"],
            scope_identity(metadata),
        )

        if key in seen:
            raise ValueError(
                "Duplicate evaluation record."
            )

        seen.add(key)
        records.append(record)

    if not records:
        raise ValueError(
            "No valid capture records found."
        )

    return records


async def evaluate_application(
    file_path,
    metric_name="context_precision",
):

    supported_metrics = (
        "context_precision",
        "context_recall",
        "faithfulness",
        "factual_correctness",
        "answer_relevancy",
    )

    if metric_name not in supported_metrics:
        raise ValueError(
            "Unsupported evaluation metric."
        )

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError(
            "Evaluation requires local Ollama."
        )

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    from ragas.metrics.collections import (
        ContextPrecision,
        ContextRecall,
        AnswerRelevancy,
    )

    from ragas.embeddings.base import (
        embedding_factory,
    )

    from .answer_metrics import (
        build_answer_metrics,
    )
    from .evaluation_retry import (
        evaluate_with_retry,
    )
    records = load_capture_records(file_path)

    answer_metric = metric_name in (
        "faithfulness",
        "factual_correctness",
    )
    retry_enabled = (
        answer_metric
        and os.getenv(
            "RAG_EVALUATION_RETRY",
            "false",
        ).lower() == "true"
    )

    max_attempts = 2 if retry_enabled else 1

    print(
        "Structural retry enabled:",
        retry_enabled,
    )

    print(
        "Maximum evaluation attempts:",
        max_attempts,
    )
    metric_profile = (
        os.getenv(
            "RAG_ANSWER_METRIC_PROFILE",
            "local-unified-v2",
        )
        if answer_metric
        else "ragas-native-v1"
    )

    print("Evaluation provider: Ollama")
    print("Evaluation judge:", JUDGE_MODEL)
    print("Metric:", metric_name)
    print("Metric profile:", metric_profile)
    print("Records:", len(records))

    counts = {
        "success": 0,
        "failed": 0,
        "not_applicable": 0,
        "undefined": 0,
    }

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

        
        if answer_metric:

            metric = build_answer_metrics(
                judge,
                profile=metric_profile,
            )[metric_name]

        elif metric_name == "answer_relevancy":

            embeddings = embedding_factory(
                "openai",
                model=EMBEDDING_MODEL,
                client=client,
                interface="modern",
            )

            metric = AnswerRelevancy(
                llm=judge,
                embeddings=embeddings,
                strictness=3,
            )

            print(
                "Embedding model:",
                EMBEDDING_MODEL,
                flush=True,
            )

            print(
                "Relevancy strictness:",
                3,
                flush=True,
            )

        else:

            metric = {
                "context_precision": ContextPrecision,
                "context_recall": ContextRecall,
            }[metric_name](llm=judge)


        print(
            "Metric initialized:",
            type(metric).__name__,
            flush=True,
        )

        for record in records:

            print("\n" + "=" * 60)
            print("Case:", record["case_id"])
            print("Engine:", record["engine"])
            print("Prompt:", record["prompt_profile"])

            result_data = {
                "retrieval_metadata": validate_capture_scope(record),
                "case_id": record["case_id"],
                "engine": record["engine"],
                "prompt_profile": record["prompt_profile"],
                "generation_model": record["model"],
                "judge_model": JUDGE_MODEL,
                "metric": metric_name,
                "metric_profile": metric_profile,
                "top_k": record["top_k"],
                "threshold": record["threshold"],
                "context_sha256": record[
                    "context_sha256"
                ],
                "score": None,
                "status": "pending",
                "record_origin": record.get(
                    "record_origin",
                    "application-capture",
                ),
                "expected_score": record.get(
                    f"expected_{metric_name.removeprefix('context_')}"
                ),
                "captured_at": record.get(
                    "captured_at"
                ),
                "retry_policy": (
                    "structural-once-v1"
                    if retry_enabled
                    else "disabled"
                ),

                "attempts": 0,

                "validation_failures": 0,

                "recovered": False,

                "attempt_errors": [],
                "embedding_model": (
                    EMBEDDING_MODEL
                    if metric_name == "answer_relevancy"
                    else None
                ),

                "strictness": (
                    3
                    if metric_name == "answer_relevancy"
                    else None
                ),
            }

            start = perf_counter()

            try:

                contexts = record["retrieved_contexts"]

                response = record.get(
                    "response", ""
                )

                arguments = None

                # Answerability policy.

                if not record["answerable"]:

                    result_data["status"] = (
                        "not_applicable"
                    )

                    result_data["reason"] = (
                        "Unanswerable reference case; "
                        "evaluate abstention separately."
                    )

                # Retrieval metrics.

                elif metric_name in (
                    "context_precision",
                    "context_recall",
                ):

                    if not contexts:

                        if metric_name == "context_recall":

                            result_data["score"] = 0.0

                            result_data["status"] = (
                                "success"
                            )

                            result_data["score_origin"] = (
                                "deterministic-empty-retrieval"
                            )

                            result_data["reason"] = (
                                "No evidence retrieved "
                                "for an answerable question."
                            )

                        else:

                            result_data["status"] = (
                                "not_applicable"
                            )

                            result_data["reason"] = (
                                "No retrieved passages "
                                "to rank."
                            )

                    else:

                        arguments = {
                            "user_input": record["question"],
                            "reference": record["reference"],
                            "retrieved_contexts": contexts,
                        }
                
                elif metric_name == "answer_relevancy":

                    if not isinstance(response, str):

                        raise ValueError(
                            "Invalid response type."
                        )

                    elif not response.strip():

                        result_data["status"] = (
                            "not_applicable"
                        )

                        result_data["reason"] = (
                            "No generated response available."
                        )

                    else:

                        arguments = {
                            "user_input": record["question"],
                            "response": response,
                        }

                # Answer quality metrics.

                elif not isinstance(response, str):

                    raise ValueError(
                        "Invalid response type."
                    )

                elif not response.strip():

                    result_data["status"] = (
                        "not_applicable"
                    )

                    result_data["reason"] = (
                        "No generated response available."
                    )

                elif metric_name == "faithfulness":

                    if not contexts:

                        result_data["status"] = (
                            "not_applicable"
                        )

                        result_data["reason"] = (
                            "No retrieved evidence for "
                            "faithfulness evaluation."
                        )

                    else:

                        arguments = {
                            "user_input": record["question"],
                            "response": response,
                            "retrieved_contexts": contexts,
                        }

                elif metric_name == "factual_correctness":

                    arguments = {
                        "response": response,
                        "reference": record["reference"],
                    }

                # Common metric execution.

                if arguments is not None:

                    result = await evaluate_with_retry(
                        metric=metric,
                        arguments=arguments,
                        result_data=result_data,
                        timeout=EVALUATION_TIMEOUT,
                        max_attempts=max_attempts,
                    )

                    score = float(result.value)

                    
                    if (
                        math.isnan(score)
                        and metric_name == "faithfulness"
                    ):

                        result_data["status"] = "undefined"

                        result_data["reason"] = (
                            "Faithfulness returned NaN; "
                            "inspect extracted claims."
                        )

                        result_data["score_origin"] = "ragas"

                    else:

                        if not math.isfinite(score):

                            raise ValueError(
                                "Non-finite evaluation score."
                            )

                        if metric_name == "answer_relevancy":

                            tolerance = 1e-6

                            if not (
                                -1.0 - tolerance
                                <= score
                                <= 1.0 + tolerance
                            ):

                                raise ValueError(
                                    "Invalid answer relevancy score."
                                )

                        elif not 0.0 <= score <= 1.0:

                            raise ValueError(
                                "Invalid evaluation score."
                            )

                        result_data["score"] = score

                        result_data["status"] = "success"

                        result_data["score_origin"] = "ragas"


                if result_data["status"] == "pending":

                    raise RuntimeError(
                        "No evaluation outcome assigned."
                    )

                if result_data["score"] is not None:

                    print(
                        f"{metric_name}: "
                        f"{result_data['score']:.4f}"
                    )

            except Exception as exc:

                result_data["score"] = None

                result_data["status"] = "failed"

                result_data["error_type"] = (
                    type(exc).__name__
                )

                print(
                    "Evaluation error:",
                    type(exc).__name__,
                    flush=True,
                )

                if isinstance(exc, NameError):

                    print(
                        "Undefined name:",
                        exc.name,
                        flush=True,
                    )

                if os.getenv(
                    "RAG_EVALUATION_DEBUG"
                ) == "true":

                    import traceback
                    traceback.print_exc()

            finally:

                result_data["duration_seconds"] = round(
                    perf_counter() - start,
                    3,
                )

                counts[result_data["status"]] += 1

                print(
                    "Status:",
                    result_data["status"],
                )

                print(
                    "EVALUATION_JSON:",
                    json.dumps(
                        result_data,
                        ensure_ascii=True,
                        allow_nan=False,
                    ),
                    flush=True,
                )

    print("\n" + "=" * 60)
    print("EVALUATION SUMMARY")
    print("Successful:", counts["success"])
    print("Failed:", counts["failed"])
    print("Skipped:", counts["not_applicable"])
    print("Undefined:", counts["undefined"])
    print("Total:", len(records))

    if sum(counts.values()) != len(records):

        raise RuntimeError(
            "Evaluation counter mismatch."
        )

    if counts["failed"]:

        raise RuntimeError(
            "One or more evaluations failed."
        )



def run_application_evaluation(
    file_path,
    metric_name="context_precision",
):

    asyncio.run(
        evaluate_application(
            file_path,
            metric_name,
        )
    )
