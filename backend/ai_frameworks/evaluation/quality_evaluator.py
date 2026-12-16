
import json

from collections import Counter
from statistics import mean
from time import perf_counter
from .scope_metadata import (
    validate_capture_scope,
    get_result_scope_metadata,
)
from .application_evaluator import (
    load_capture_records,
)

from .abstention_metrics import (
    calculate_abstention_metrics,
)

from ai_frameworks.benchmarks.metrics import (
    calculate_citation_metrics,
)


QUALITY_PROFILE = "application-quality-v1"


def safe_ratio(numerator, denominator):

    return (
        numerator / denominator
        if denominator
        else None
    )


def evaluate_quality_record(record):

    response = record["response"]

    source_count = len(record["sources"])

    citation_metrics = calculate_citation_metrics(
        answer=response,
        source_count=source_count,
    )

    abstention_metrics = calculate_abstention_metrics(
        response=response,
        answerable=record["answerable"],
        source_count=source_count,
        generation_performed=record["generation_performed"],
    )

    # Verify compatibility with captured benchmark metrics.

    benchmark_metrics = record["metrics"]

    for key in (
        "valid_citations",
        "invalid_citations",
    ):

        if (
            key in benchmark_metrics
            and benchmark_metrics[key]
            != citation_metrics[key]
        ):

            raise ValueError(
                f"Captured citation metric mismatch: {key}"
            )

    if record["engine"] == "langflow":

        retrieved = benchmark_metrics.get(
            "retrieved_chunks"
        )

        supplied = benchmark_metrics.get(
            "supplied_chunks"
        )

        if (
            type(retrieved) is not int
            or type(supplied) is not int
            or retrieved < 0
            or supplied < 0
            or supplied > retrieved
            or supplied != source_count
        ):
            raise ValueError(
                "Invalid Langflow retrieved or supplied "
                "source count."
            )

    elif (
        "retrieved_chunks" in benchmark_metrics
        and benchmark_metrics["retrieved_chunks"]
        != source_count
    ):
        raise ValueError(
            "Captured source count mismatch."
        )

    # Only answer attempts to answerable questions
    # are included in the citation presence rate.

    citation_required = (

        record["answerable"]

        and abstention_metrics["response_type"]
        == "answer_attempt"
    )

    return {
        "retrieval_metadata": validate_capture_scope(record),

        "case_id": record["case_id"],

        "engine": record["engine"],

        "provider": record["provider"],

        "generation_model": record["model"],

        "prompt_profile": record["prompt_profile"],

        "quality_profile": QUALITY_PROFILE,

        "top_k": record["top_k"],

        "threshold": record["threshold"],

        "captured_at": record["captured_at"],

        "context_sha256": record["context_sha256"],

        "record_origin": record.get(
            "record_origin",
            "application-capture",
        ),

        "source_count": source_count,

        "citation_required": citation_required,

        "citation_metrics": citation_metrics,

        "abstention_metrics": abstention_metrics,

        "performance_metrics": {

            key: benchmark_metrics.get(key)

            for key in (
                "routing_ms",
                "retrieval_ms",
                "first_token_ms",
                "end_to_end_first_token_ms",
                "generation_ms",
                "total_ms",
                "graph_nodes",
                "retrieved_chunks",
                "supplied_chunks",
                "average_similarity",
                "highest_similarity",
                "answer_characters",
            )
        },
    }

def quality_configuration(record):
    """Identify compatible quality evaluation settings."""

    metadata = get_result_scope_metadata(record)

    return {
        "provider": record["provider"],

        "generation_model": record["generation_model"],

        "prompt_profile": record["prompt_profile"],

        "quality_profile": record["quality_profile"],

        "top_k": record["top_k"],

        "threshold": record["threshold"],

        "retrieval_scope_profile":
            metadata["retrieval_scope_profile"],

        "dataset_sha256":
            metadata["dataset_sha256"],

        "embedding_provider":
            metadata["embedding_provider"],

        "embedding_model":
            metadata["embedding_model"],

        "abstention_profile":
            record["abstention_metrics"].get(
                "abstention_profile",
                "legacy-unspecified-v1",
            ),
    }


def quality_configuration_key(record):
    """Build a deterministic comparison key."""

    return json.dumps(
        quality_configuration(record),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def group_quality_results(results):
    """Separate incompatible evaluation configurations."""

    groups = {}

    for record in results:

        key = quality_configuration_key(record)

        groups.setdefault(key, []).append(record)

    return list(groups.values())


def summarize_quality_groups(results):
    """Calculate summaries independently per configuration."""

    summaries = []

    for group in group_quality_results(results):

        summary = summarize_quality(group)

        summary["configuration"] = (
            quality_configuration(group[0])
        )

        summary["engine_counts"] = dict(
            Counter(
                record["engine"]
                for record in group
            )
        )

        summaries.append(summary)

    return summaries

def summarize_quality(results):

    outcomes = Counter(
        item["abstention_metrics"]["abstention_outcome"]
        for item in results
    )

    configurations = {
        quality_configuration_key(record)
        for record in results
    }

    if len(configurations) > 1:
        raise ValueError(
            "Cannot summarize incompatible quality "
            "evaluation configurations."
        )

    applicable_citations = [

        item for item in results

        if item["citation_required"]
    ]

    cited_answers = sum(

        item["citation_metrics"]["citation_present"]

        for item in applicable_citations
    )

    valid_citation_answers = sum(

        item["citation_metrics"]["citation_indices_valid"]
        is True

        for item in applicable_citations
    )

    total_citations = sum(

        item["citation_metrics"]["citation_count"]

        for item in results
    )

    valid_citations = sum(

        item["citation_metrics"]["valid_citation_occurrences"]

        for item in results
    )

    invalid_citations = sum(

        item["citation_metrics"]["invalid_citation_occurrences"]

        for item in results
    )

    answerable = [

        item["abstention_metrics"]

        for item in results

        if item["abstention_metrics"]["answerable"]
    ]

    unanswerable = [

        item["abstention_metrics"]

        for item in results

        if not item["abstention_metrics"]["answerable"]
    ]

    classified_answerable = [

        item for item in answerable

        if item["false_refusal"] is not None
    ]

    classified_unanswerable = [

        item for item in unanswerable

        if item["correct_abstention"] is not None
    ]

    classified = [

        item["abstention_metrics"]

        for item in results

        if item["abstention_metrics"][
            "abstention_decision_correct"
        ] is not None
    ]

    correct_decisions = sum(

        item["abstention_decision_correct"] is True

        for item in classified
    )

    false_refusals = sum(

        item["false_refusal"] is True

        for item in classified_answerable
    )

    correct_abstentions = sum(

        item["correct_abstention"] is True

        for item in classified_unanswerable
    )

    review_count = sum(

        item["abstention_metrics"][
            "manual_review_required"
        ]

        for item in results
    )

    latencies = [

        item["performance_metrics"]["total_ms"]

        for item in results

        if item["performance_metrics"]["total_ms"]
        is not None
    ]

    return {

        "quality_profile": QUALITY_PROFILE,

        "records": len(results),

        "answerable_records": len(answerable),

        "unanswerable_records": len(unanswerable),

        "classified_records": len(classified),

        "classified_answerable_records":
            len(classified_answerable),

        "classified_unanswerable_records":
            len(classified_unanswerable),

        "manual_review_required": review_count,

        "classification_coverage": safe_ratio(
            len(classified),
            len(results),
        ),

        "abstention_outcomes": dict(outcomes),

        "citation_applicable_records":
            len(applicable_citations),

        "answers_with_citations": cited_answers,

        "answers_with_valid_citations":
            valid_citation_answers,

        "citation_presence_rate": safe_ratio(
            cited_answers,
            len(applicable_citations),
        ),

        "valid_cited_answer_rate": safe_ratio(
            valid_citation_answers,
            len(applicable_citations),
        ),

        "citation_occurrences": total_citations,

        "valid_citation_occurrences": valid_citations,

        "invalid_citation_occurrences":
            invalid_citations,

        "citation_validity_rate": safe_ratio(
            valid_citations,
            total_citations,
        ),

        "false_refusals": false_refusals,

        "false_refusal_rate": safe_ratio(
            false_refusals,
            len(classified_answerable),
        ),

        "correct_abstentions": correct_abstentions,

        "correct_abstention_rate": safe_ratio(
            correct_abstentions,
            len(classified_unanswerable),
        ),

        "abstention_decision_accuracy": safe_ratio(
            correct_decisions,
            len(classified),
        ),

        "average_generation_pipeline_ms": (
            round(mean(latencies), 2)
            if latencies
            else None
        ),
    }


def run_quality_evaluation(file_path):
    records = load_capture_records(file_path)
    results = []
    failed = 0

    print("Quality profile:", QUALITY_PROFILE)
    print("Records:", len(records))
    print("AI inference required: False")

    for record in records:
        start = perf_counter()

        print("\n" + "=" * 60)
        print("Case:", record["case_id"])
        print("Engine:", record["engine"])
        print("Prompt:", record["prompt_profile"])

        try:
            result = evaluate_quality_record(record)

            result["status"] = "success"

            result["duration_seconds"] = round(
                perf_counter() - start,
                6,
            )

            payload = json.dumps(
                result,
                ensure_ascii=True,
                allow_nan=False,
            )

            print(
                "Citation present:",
                result["citation_metrics"]["citation_present"],
            )

            print(
                "Abstention outcome:",
                result["abstention_metrics"]["abstention_outcome"],
            )

            results.append(result)

            print(
                "QUALITY_JSON:",
                payload,
                flush=True,
            )

        except Exception as exc:
            failed += 1

            print(
                "QUALITY_FAILED:",
                json.dumps({
                    "case_id": record["case_id"],
                    "engine": record["engine"],
                    "prompt_profile": record["prompt_profile"],
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "reason": str(exc),
                }),
                flush=True,
            )

    summaries = summarize_quality_groups(results)

    print("\n" + "=" * 60)
    print("APPLICATION QUALITY SUMMARY")

    print("Input records:", len(records))
    print("Successful:", len(results))
    print("Failed:", failed)
    print("Configuration groups:", len(summaries))

    for index, group_summary in enumerate(
        summaries,
        start=1,
    ):
        print("\n" + "-" * 60)
        print(f"QUALITY CONFIGURATION {index}")

        for key, value in group_summary["configuration"].items():
            print(f"{key}: {value}")

        print("\nQuality metrics:")

        for key, value in group_summary.items():
            if key != "configuration":
                print(f"{key}: {value}")

        print(
            "QUALITY_GROUP_SUMMARY_JSON:",
            json.dumps(
                group_summary,
                allow_nan=False,
            ),
            flush=True,
        )

    if len(summaries) == 1:
        summary = dict(summaries[0])

    elif not summaries:
        summary = summarize_quality([])

    else:
        summary = {
            "quality_profile": QUALITY_PROFILE,
            "configuration_groups": len(summaries),
            "pooled_metrics": False,
            "groups": summaries,
        }

    summary.update({
        "input_records": len(records),
        "successful": len(results),
        "failed": failed,
    })

    print(
        "QUALITY_SUMMARY_JSON:",
        json.dumps(
            summary,
            allow_nan=False,
        ),
        flush=True,
    )

    if failed:
        raise RuntimeError(
            "One or more quality evaluations failed."
        )
