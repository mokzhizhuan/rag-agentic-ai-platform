"""Merge local evaluation logs without running AI inference."""
import json
import math
from pathlib import Path
from .scope_metadata import (
    get_result_scope_metadata,
    scope_identity,
)
PROFILES = {
    "context_precision": "ragas-native-v1",
    "context_recall": "ragas-native-v1",
    "faithfulness": "local-unified-id-v2",
    "factual_correctness": "local-unified-id-v2",
    "answer_relevancy": "ragas-native-v1",
}
IDENTITY = (
    "case_id", "engine", "prompt_profile", "generation_model",
    "top_k", "threshold", "captured_at", "context_sha256",
)


def read_records(path, prefix):
    raw = Path(path).read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    records = []
    for line in raw.decode(encoding).splitlines():
        if line.startswith(prefix + ":"):
            row = json.loads(line.split(":", 1)[1])
            if not isinstance(row, dict):
                raise ValueError("Expected JSON object.")
            records.append(row)
        elif line.startswith("QUALITY_FAILED:"):
            raise ValueError("Quality log contains failed records.")
    if not records:
        raise ValueError(f"No {prefix} records in {Path(path).name}")
    return records



def capture_key(row):
    """Identify a capture and its retrieval configuration."""

    if any(
        key not in row or row[key] is None
        for key in IDENTITY
    ):
        raise ValueError(
            "Missing capture identity fields."
        )

    if (
        not isinstance(row["captured_at"], str)
        or not row["captured_at"].strip()
    ):
        raise ValueError(
            "Missing capture timestamp."
        )

    metadata = get_result_scope_metadata(row)

    identity = [
        row[key]
        for key in IDENTITY
    ]

    identity.append(
        scope_identity(metadata)
    )

    return json.dumps(
        identity,
        separators=(",", ":"),
        allow_nan=False,
    )



def validate_metric(row):
    metric = row["metric"]
    if metric not in PROFILES or row["metric_profile"] != PROFILES[metric]:
        raise ValueError("Unexpected metric or profile.")
    if row["judge_model"] != "qwen2.5:3b":
        raise ValueError("Unexpected judge model.")
    if metric == "answer_relevancy" and (
        row.get("embedding_model") != "nomic-embed-text" or row.get("strictness") != 3
    ):
        raise ValueError("Unexpected relevancy configuration.")
    status, score = row["status"], row["score"]
    if status not in ("success", "undefined", "not_applicable", "failed"):
        raise ValueError("Unknown evaluation status.")
    if status == "success":
        low, high = (-1.000001, 1.000001) if metric == "answer_relevancy" else (0, 1)
        if type(score) not in (int, float) or not math.isfinite(score) or not low <= score <= high:
            raise ValueError("Invalid metric score.")
    elif score is not None:
        raise ValueError("Non-successful metric must have null score.")



def validate_abstention_profile(row):
    """Validate the version of the abstention heuristic."""

    metrics = row.get("abstention_metrics")

    if not isinstance(metrics, dict):

        raise ValueError(
            "Invalid abstention metrics."
        )

    profile = metrics.get(
        "abstention_profile",
        "legacy-unspecified-v1",
    )

    if profile not in (
        "legacy-unspecified-v1",
        "abstention-heuristic-v1",
        "abstention-heuristic-v2",
        "abstention-heuristic-v3",
    ):

        raise ValueError(
            "Unsupported abstention profile."
        )

    metadata = get_result_scope_metadata(row)

    if (
        metadata["retrieval_scope_profile"]
        == "document-scoped-v1"
        and profile not in (
            "abstention-heuristic-v2",
            "abstention-heuristic-v3",
        )
    ):

        raise ValueError(
            "Controlled evaluation requires "
            "abstention heuristic v2 or v3."
        )

    return profile



def aggregate_records(quality_rows, metric_rows):
    responses = {}
    for row in quality_rows:
        if (
            row.get("status", "success") != "success"
            or row["quality_profile"] != "application-quality-v1"
        ):
            raise ValueError("Invalid quality record.")
        validate_abstention_profile(row)
        key = capture_key(row)
        if key in responses:
            raise ValueError("Duplicate quality record.")
        responses[key] = {
            **{field: row[field] for field in IDENTITY},

            "retrieval_metadata":
                get_result_scope_metadata(row),

            "provider": row["provider"],
            "quality_profile": row["quality_profile"],
            "source_count": row["source_count"],
            "citation_required": row["citation_required"],
            "citation_metrics": row["citation_metrics"],
            "abstention_metrics": row["abstention_metrics"],
            "performance_metrics": row["performance_metrics"],
            "metrics": {},
        }
    if not responses:
        raise ValueError("No quality records.")
    for row in metric_rows:
        validate_metric(row)
        key = capture_key(row)
        if key not in responses:
            raise ValueError("Metric has no matching quality capture.")
        metrics = responses[key]["metrics"]
        name = row["metric"]
        if name in metrics:
            raise ValueError("Duplicate metric for capture.")
        metrics[name] = {field: row.get(field) for field in (
            "metric_profile", "judge_model", "embedding_model", "strictness",
            "score", "status", "duration_seconds", "retry_policy", "attempts",
            "validation_failures", "recovered", "score_origin", "error_type",
        )}
    for response in responses.values():
        if set(response["metrics"]) != set(PROFILES):
            raise ValueError("Incomplete metric set.")
    return {
        "schema_version": "evaluation-bundle-v1",
        "metric_profiles": PROFILES.copy(),
        "response_count": len(responses),
        "metric_count": len(responses) * len(PROFILES),
        "responses": list(responses.values()),
    }


def build_bundle(quality_path, metric_paths):
    quality_rows = read_records(quality_path, "QUALITY_JSON")
    metric_rows = [
        row for path in metric_paths
        for row in read_records(path, "EVALUATION_JSON")
    ]
    return aggregate_records(quality_rows, metric_rows)


def run_aggregation(quality_path, metric_paths, output_path):
    bundle = build_bundle(quality_path, metric_paths)
    output = Path(output_path)
    payload = json.dumps(bundle, indent=2, ensure_ascii=True, allow_nan=False)
    # Never overwrite an existing experiment.
    with output.open("x", encoding="utf-8") as file:
        file.write(payload + "\n")
    print("Responses:", bundle["response_count"])
    print("Metric records:", bundle["metric_count"])
    print("Bundle:", output)
    print("AGGREGATION: PASS")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--quality", required=True)
    parser.add_argument("--metrics", nargs="+", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    run_aggregation(args.quality, args.metrics, args.output)
