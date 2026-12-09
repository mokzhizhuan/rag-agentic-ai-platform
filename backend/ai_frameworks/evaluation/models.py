
from django.db import models


class EvaluationRun(models.Model):

    owner_sub = models.CharField(
        max_length=120,
        db_index=True,
    )

    name = models.CharField(
        max_length=200,
    )

    schema_version = models.CharField(
        max_length=50,
    )

    bundle_sha256 = models.CharField(
        max_length=64,
    )

    configuration = models.JSONField(
        default=dict,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:

        ordering = ["-created_at", "-id"]

        constraints = [

            models.UniqueConstraint(
                fields=[
                    "owner_sub",
                    "bundle_sha256",
                ],
                name="unique_eval_owner_bundle",
            ),

        ]

        indexes = [

            models.Index(
                fields=[
                    "owner_sub",
                    "created_at",
                ],
                name="eval_owner_created_idx",
            ),

        ]

    def __str__(self):

        return self.name


class EvaluationResponse(models.Model):

    run = models.ForeignKey(
        EvaluationRun,
        on_delete=models.CASCADE,
        related_name="responses",
    )

    capture_key = models.CharField(
        max_length=64,
    )

    case_id = models.CharField(
        max_length=120,
    )

    engine = models.CharField(
        max_length=20,
        choices=[
            ("custom", "Custom Python"),
            ("langchain", "LangChain"),
            ("langgraph", "LangGraph"),
            ("llamaindex", "LlamaIndex"),
            ("langflow", "Langflow"),
        ],
    )

    prompt_profile = models.CharField(
        max_length=60,
    )

    provider = models.CharField(
        max_length=30,
    )

    generation_model = models.CharField(
        max_length=120,
    )

    top_k = models.PositiveIntegerField()

    threshold = models.FloatField()

    captured_at = models.DateTimeField()

    context_sha256 = models.JSONField(
        default=list,
    )

    retrieval_metadata = models.JSONField(
        default=dict,
    )

    quality_profile = models.CharField(
        max_length=60,
    )

    source_count = models.PositiveIntegerField()

    citation_required = models.BooleanField()

    citation_metrics = models.JSONField(
        default=dict,
    )

    abstention_metrics = models.JSONField(
        default=dict,
    )

    performance_metrics = models.JSONField(
        default=dict,
    )

    class Meta:

        constraints = [

            models.UniqueConstraint(
                fields=[
                    "run",
                    "capture_key",
                ],
                name="unique_eval_run_capture",
            ),

        ]

        indexes = [

            models.Index(
                fields=["run", "engine"],
                name="eval_response_engine_idx",
            ),

            models.Index(
                fields=["run", "prompt_profile"],
                name="eval_response_prompt_idx",
            ),

            models.Index(
                fields=["run", "case_id"],
                name="eval_response_case_idx",
            ),

        ]

    def __str__(self):

        return (
            f"{self.case_id} - {self.engine}"
        )


class EvaluationMetricResult(models.Model):

    response = models.ForeignKey(
        EvaluationResponse,
        on_delete=models.CASCADE,
        related_name="metrics",
    )

    metric_name = models.CharField(
        max_length=60,
    )

    metric_profile = models.CharField(
        max_length=60,
    )

    judge_model = models.CharField(
        max_length=120,
    )

    embedding_model = models.CharField(
        max_length=120,
        null=True,
        blank=True,
    )

    strictness = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    score = models.FloatField(
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=[
            ("success", "Success"),
            ("failed", "Failed"),
            ("undefined", "Undefined"),
            ("not_applicable", "Not applicable"),
        ],
    )

    duration_seconds = models.FloatField(
        null=True,
        blank=True,
    )

    execution_metadata = models.JSONField(
        default=dict,
    )

    class Meta:

        constraints = [

            models.UniqueConstraint(
                fields=[
                    "response",
                    "metric_name",
                ],
                name="unique_eval_response_metric",
            ),

            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="success",
                        score__isnull=False,
                    )
                    |
                    models.Q(
                        status__in=[
                            "failed",
                            "undefined",
                            "not_applicable",
                        ],
                        score__isnull=True,
                    )
                ),
                name="eval_metric_status_score",
            ),

        ]

        indexes = [

            models.Index(
                fields=[
                    "metric_name",
                    "status",
                ],
                name="eval_metric_status_idx",
            ),

        ]

    def __str__(self):

        return (
            f"{self.metric_name}: {self.score}"
        )


# Phase 15: separate from the historical, imported evaluation schema.
from uuid import uuid4


class QualityDataset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_sub = models.CharField(max_length=120, db_index=True)
    series_id = models.UUIDField(default=uuid4, editable=False)
    number = models.PositiveIntegerField(default=1)
    name = models.CharField(max_length=100)
    cases = models.JSONField()
    digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub', 'series_id', 'number'], name='quality_dataset_version_unique')]


class QualityJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_sub = models.CharField(max_length=120, db_index=True)
    dataset = models.ForeignKey(QualityDataset, on_delete=models.PROTECT, related_name='quality_jobs')
    baseline = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='candidates')
    request_id = models.UUIDField()
    configuration = models.JSONField()
    status = models.CharField(max_length=24, default='queued', db_index=True)
    cursor = models.PositiveIntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    results = models.JSONField(default=list)
    gate = models.JSONField(default=dict)
    error_code = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub', 'request_id'], name='quality_job_request_unique')]
        indexes = [models.Index(fields=['status', 'created_at'], name='quality_job_status_idx'),
                   models.Index(fields=['owner_sub', '-created_at'], name='quality_job_owner_idx')]
