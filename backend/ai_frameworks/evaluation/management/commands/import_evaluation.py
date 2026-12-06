
import hashlib
import json
import math
import re

from datetime import datetime, timezone
from pathlib import Path

from django.core.management.base import (
    BaseCommand,
    CommandError,
)

from django.db import transaction

from ai_frameworks.evaluation.models import (
    EvaluationRun,
    EvaluationResponse,
    EvaluationMetricResult,
)

from ai_frameworks.evaluation.result_aggregator import (
    PROFILES,
    IDENTITY,
    capture_key,
    validate_metric,
)

from ai_frameworks.evaluation.scope_metadata import (
    get_result_scope_metadata,
    LEGACY_PROFILE,
)

from ai_frameworks.evaluation.result_aggregator import (
    validate_abstention_profile,
)

SCHEMA_VERSION = "evaluation-bundle-v1"

ENGINES = {
    "custom",
    "langchain",
    "langgraph",
    "llamaindex",
    "langflow",
}


def canonical_json(value):

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def fingerprint(value):

    return hashlib.sha256(
        canonical_json(value).encode("utf-8")
    ).hexdigest()


def database_capture_fingerprint(row):
    """Generate a compatible database capture identity."""

    metadata = get_result_scope_metadata(row)

    # Preserve the original identity for historical records.
    if (
        metadata["retrieval_scope_profile"]
        == LEGACY_PROFILE
    ):

        return fingerprint({
            key: row[key]
            for key in IDENTITY
        })

    # Include retrieval scope in new evaluation identities.
    return hashlib.sha256(
        capture_key(row).encode("utf-8")
    ).hexdigest()


def require_text(value, field, limit):

    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
    ):
        raise ValueError(
            f"Invalid field: {field}"
        )

    return value


def parse_timestamp(value):

    value = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if value.tzinfo is None:
        raise ValueError(
            "Capture timestamp must include timezone."
        )

    return value.astimezone(timezone.utc)


V2_SCHEMA = "evaluation-bundle-v2"
APPROVED_V2_SHA256 = "87ba96efce6b807963e832664056d6f1ed5811559426b4c2948b7bc0dba2f185"
BASELINE_SHA256 = "bdb0751cfbdc7f62a1406009223a1861456385096a753d9fae9d61522c732388"


def validate_v2_bundle(bundle):
    """Accept only the reviewed, immutable controlled V2 experiment."""
    if not isinstance(bundle, dict) or bundle.get("schema_version") != V2_SCHEMA:
        raise ValueError("Unsupported V2 bundle schema.")
    # The pinned canonical digest covers every field, including nested metadata.
    # This is an allowlist, not general-purpose V2 schema validation.
    if fingerprint(bundle) != APPROVED_V2_SHA256:
        raise ValueError("V2 bundle is not the approved controlled experiment.")
    return bundle["responses"]


def validate_v2_owner(owner_sub):
    if not EvaluationRun.objects.filter(
        owner_sub=owner_sub,
        schema_version=SCHEMA_VERSION,
        bundle_sha256=BASELINE_SHA256,
    ).exists():
        raise ValueError("V2 requires the original historical baseline owner.")


def run_configuration(bundle, responses):
    result = {
        "metric_profiles": bundle["metric_profiles"],
        "response_count": len(responses),
        "metric_count": bundle["metric_count"],
        "ownership_method": "operator-confirmed",
    }
    if bundle["schema_version"] == V2_SCHEMA:
        result["provenance"] = bundle["provenance"].copy()
        result["ownership_method"] = "operator-confirmed-baseline-owner"
    return result


def metric_execution_metadata(schema, row, result):
    if schema == V2_SCHEMA:
        # Only invoked for a fingerprint-validated bundle. Preserve all approved
        # diagnostic fields, excluding columns already stored on the model.
        columns = {
            "metric_profile", "judge_model", "embedding_model", "strictness",
            "score", "status", "duration_seconds",
        }
        return {
            **{key: value for key, value in result.items() if key not in columns},
            "response_sha256": row["response_sha256"],
            "extraction_summary": row["extraction_summary"].copy(),
        }
    return {
        key: result.get(key)
        for key in (
            "retry_policy", "attempts", "validation_failures", "recovered",
            "score_origin", "error_type",
        )
    }


def validate_bundle(bundle):

    if not isinstance(bundle, dict):
        raise ValueError("Invalid bundle object.")

    if bundle.get("schema_version") == V2_SCHEMA:
        return validate_v2_bundle(bundle)

    if bundle["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported bundle schema.")

    if bundle["metric_profiles"] != PROFILES:
        raise ValueError("Unexpected metric profiles.")

    responses = bundle["responses"]

    if not isinstance(responses, list) or not responses:
        raise ValueError("No evaluation responses.")

    if bundle["response_count"] != len(responses):
        raise ValueError("Response count mismatch.")

    seen = set()

    metric_count = 0

    for row in responses:
        get_result_scope_metadata(row)
        validate_abstention_profile(row)

        identity = capture_key(row)

        if identity in seen:
            raise ValueError("Duplicate capture.")

        seen.add(identity)

        require_text(row["case_id"], "case_id", 120)

        require_text(
            row["prompt_profile"],
            "prompt_profile",
            60,
        )

        require_text(
            row["generation_model"],
            "generation_model",
            120,
        )

        if row["engine"] not in ENGINES:
            raise ValueError("Unsupported engine.")

        if row["provider"] != "ollama":
            raise ValueError("Only local Ollama bundles supported.")

        if row["quality_profile"] != "application-quality-v1":
            raise ValueError("Unexpected quality profile.")

        parse_timestamp(row["captured_at"])

        if (
            type(row["top_k"]) is not int
            or not 1 <= row["top_k"] <= 20
        ):
            raise ValueError("Invalid top_k.")

        threshold = row["threshold"]

        if (
            type(threshold) not in (int, float)
            or not math.isfinite(threshold)
            or not -1 <= threshold <= 1
        ):
            raise ValueError("Invalid threshold.")

        source_count = row["source_count"]

        if (
            type(source_count) is not int
            or not 0 <= source_count <= row["top_k"]
        ):
            raise ValueError("Invalid source count.")

        hashes = row["context_sha256"]

        if (
            not isinstance(hashes, list)
            or len(hashes) != source_count
            or any(
                not isinstance(value, str)
                or not re.fullmatch(
                    r"[0-9a-f]{64}", value
                )
                for value in hashes
            )
        ):
            raise ValueError("Invalid context fingerprints.")

        if type(row["citation_required"]) is not bool:
            raise ValueError("Invalid citation requirement.")

        for field in (
            "citation_metrics",
            "abstention_metrics",
            "performance_metrics",
        ):

            if not isinstance(row[field], dict):
                raise ValueError(
                    f"Invalid {field}."
                )

        if (
            type(row["abstention_metrics"]["answerable"])
            is not bool
        ):
            raise ValueError("Invalid answerability.")

        metrics = row["metrics"]

        if not isinstance(metrics, dict):
            raise ValueError("Invalid metrics object.")

        if set(metrics) != set(PROFILES):
            raise ValueError("Incomplete metric set.")

        for metric_name, result in metrics.items():

            validate_metric({
                **result,
                "metric": metric_name,
            })

            duration = result.get("duration_seconds")

            if duration is not None:

                if (
                    type(duration) not in (int, float)
                    or not math.isfinite(duration)
                    or duration < 0
                ):
                    raise ValueError(
                        "Invalid evaluation duration."
                    )

            metric_count += 1

    if bundle["metric_count"] != metric_count:
        raise ValueError("Metric count mismatch.")

    # Reject non-finite values anywhere in the bundle.
    canonical_json(bundle)

    return responses


class Command(BaseCommand):

    help = "Import a validated local AI evaluation bundle."

    def add_arguments(self, parser):

        parser.add_argument("file_path")

        parser.add_argument(
            "--owner-sub",
            required=True,
        )

        parser.add_argument(
            "--name",
            required=True,
        )

        parser.add_argument(
            "--confirm-owner",
            action="store_true",
        )

        parser.add_argument(
            "--dry-run",
            action="store_true",
        )

    def handle(self, *args, **options):

        if not options["confirm_owner"]:

            raise CommandError(
                "Confirm that this owner is the original "
                "capture owner using --confirm-owner."
            )

        try:

            owner_sub = require_text(
                options["owner_sub"],
                "owner_sub",
                120,
            )

            name = require_text(
                options["name"],
                "name",
                200,
            )

            path = Path(options["file_path"])

            if path.stat().st_size > 10 * 1024 * 1024:
                raise ValueError("Bundle exceeds 10 MB.")

            bundle = json.loads(
                path.read_text(encoding="utf-8-sig")
            )

            responses = validate_bundle(bundle)

            bundle_hash = fingerprint(bundle)

            if bundle["schema_version"] == V2_SCHEMA:
                validate_v2_owner(owner_sub)

        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ) as exc:

            raise CommandError(
                f"Bundle validation failed: {exc}"
            ) from exc

        self.stdout.write(
            f"Schema: {bundle['schema_version']}"
        )

        self.stdout.write(
            f"Responses: {len(responses)}"
        )

        self.stdout.write(
            f"Metric records: {bundle['metric_count']}"
        )

        self.stdout.write(
            f"Bundle SHA-256: {bundle_hash}"
        )

        existing = EvaluationRun.objects.filter(
            owner_sub=owner_sub,
            bundle_sha256=bundle_hash,
        ).first()

        if existing is not None:

            self.stdout.write(
                self.style.WARNING(
                    f"Already imported. Run ID: {existing.pk}"
                )
            )

            return

        if options["dry_run"]:

            self.stdout.write(
                self.style.SUCCESS(
                    "DRY RUN: PASS — no records created."
                )
            )

            return

        with transaction.atomic():

            if bundle["schema_version"] == V2_SCHEMA:
                try:
                    validate_v2_owner(owner_sub)
                except ValueError as exc:
                    raise CommandError(str(exc)) from exc

            run, created = EvaluationRun.objects.get_or_create(
                owner_sub=owner_sub,
                bundle_sha256=bundle_hash,
                defaults={
                    "name": name,
                    "schema_version": bundle["schema_version"],
                    "configuration": run_configuration(bundle, responses),
                },
            )

            if not created:

                self.stdout.write(
                    self.style.WARNING(
                        f"Already imported. Run ID: {run.pk}"
                    )
                )

                return

            for row in responses:

                response = EvaluationResponse.objects.create(

                    run=run,

                    capture_key=database_capture_fingerprint(row),

                    case_id=row["case_id"],

                    engine=row["engine"],

                    prompt_profile=row["prompt_profile"],

                    provider=row["provider"],

                    generation_model=row["generation_model"],

                    top_k=row["top_k"],

                    threshold=row["threshold"],

                    captured_at=parse_timestamp(
                        row["captured_at"]
                    ),

                    context_sha256=row["context_sha256"],

                    retrieval_metadata=get_result_scope_metadata(row),

                    quality_profile=row["quality_profile"],

                    source_count=row["source_count"],

                    citation_required=row["citation_required"],

                    citation_metrics=row["citation_metrics"],

                    abstention_metrics=row["abstention_metrics"],

                    performance_metrics=row["performance_metrics"],
                )

                for metric_name, result in row["metrics"].items():

                    EvaluationMetricResult.objects.create(

                        response=response,

                        metric_name=metric_name,

                        metric_profile=result["metric_profile"],

                        judge_model=result["judge_model"],

                        embedding_model=result.get(
                            "embedding_model"
                        ),

                        strictness=result.get(
                            "strictness"
                        ),

                        score=result["score"],

                        status=result["status"],

                        duration_seconds=result.get(
                            "duration_seconds"
                        ),

                        execution_metadata=metric_execution_metadata(
                            bundle["schema_version"], row, result,
                        ),
                    )

        self.stdout.write(
            f"Run ID: {run.pk}"
        )

        self.stdout.write(
            self.style.SUCCESS(
                "EVALUATION IMPORT: PASS"
            )
        )
