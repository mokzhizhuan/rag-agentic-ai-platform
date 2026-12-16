from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404

from rest_framework.decorators import (
    api_view,
    permission_classes,
)

from rest_framework.permissions import (
    IsAuthenticated,
)

from .scope_metadata import (
    legacy_metadata,
    validate_scope_metadata,
)

from rest_framework.response import Response

from .models import (
    EvaluationRun,
    EvaluationResponse,
    EvaluationMetricResult,
)


def serialize_run(run):

    return {
        "id": run.pk,
        "name": run.name,
        "schema_version": run.schema_version,
        "created_at": run.created_at.isoformat(),
        "configuration": run.configuration,
        "response_count": run.response_count,
        "metric_count": run.metric_count,
    }


def serialize_metric(metric):

    return {
        "metric": metric.metric_name,
        "metric_profile": metric.metric_profile,
        "judge_model": metric.judge_model,
        "embedding_model": metric.embedding_model,
        "strictness": metric.strictness,
        "score": metric.score,
        "status": metric.status,
        "duration_seconds": metric.duration_seconds,
        "execution_metadata": metric.execution_metadata,
    }


def serialize_response(item):

    retrieval_metadata = (
        legacy_metadata()
        if item.retrieval_metadata == {}
        else validate_scope_metadata(
            item.retrieval_metadata
        )
    )

    return {
        "id": item.pk,
        "case_id": item.case_id,
        "engine": item.engine,
        "prompt_profile": item.prompt_profile,
        "provider": item.provider,
        "generation_model": item.generation_model,
        "top_k": item.top_k,
        "threshold": item.threshold,
        "captured_at": item.captured_at.isoformat(),
        "quality_profile": item.quality_profile,
        "source_count": item.source_count,
        "citation_required": item.citation_required,
        "citation_metrics": item.citation_metrics,
        "abstention_metrics": item.abstention_metrics,
        "performance_metrics": item.performance_metrics,
        "metrics": {
            metric.metric_name: serialize_metric(metric)
            for metric in item.metrics.all()
        },
        "retrieval_metadata": retrieval_metadata,
    }


def owned_runs(request):

    return EvaluationRun.objects.filter(
        owner_sub=request.user.sub,
    ).annotate(
        response_count=Count(
            "responses",
            distinct=True,
        ),
        metric_count=Count(
            "responses__metrics",
            distinct=True,
        ),
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def evaluation_overview(request):

    queryset = owned_runs(request)

    total_runs = queryset.count()

    runs = queryset.order_by(
        "-created_at",
        "-id",
    )[:100]

    return Response({
        "runs": [
            serialize_run(run)
            for run in runs
        ],
        "total_runs": total_runs,
        "limit": 100,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def evaluation_detail(request, pk):

    metric_queryset = (
        EvaluationMetricResult.objects
        .order_by("metric_name")
    )

    response_queryset = (
        EvaluationResponse.objects
        .order_by(
            "prompt_profile",
            "case_id",
            "engine",
            "id",
        )
        .prefetch_related(
            Prefetch(
                "metrics",
                queryset=metric_queryset,
            )
        )
    )

    queryset = owned_runs(
        request
    ).prefetch_related(
        Prefetch(
            "responses",
            queryset=response_queryset,
        )
    )

    run = get_object_or_404(
        queryset,
        pk=pk,
    )

    return Response({
        "run": serialize_run(run),
        "responses": [
            serialize_response(item)
            for item in run.responses.all()
        ],
    })
