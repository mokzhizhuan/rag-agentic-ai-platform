from core.quotas import limit_inflight

import logging

from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.authentication import KeycloakJWTAuthentication

from .runner import (
    run_comparison,
    validate_selection,
    DEFAULT_BENCHMARK_ENGINES,
)


logger = logging.getLogger(__name__)


@api_view(["POST"])
@authentication_classes([KeycloakJWTAuthentication])
@permission_classes([IsAuthenticated])
@limit_inflight('benchmark', 'BENCHMARK_ACTIVE', 'BENCHMARK_GLOBAL_ACTIVE')
def compare_frameworks(request):

    if not isinstance(request.data, dict):
        return Response({"detail": "Invalid request body."}, status=400)

    allowed_fields = {"question", "provider", "engines", "order", "reverse_order"}
    if set(request.data) - allowed_fields:
        return Response({"detail": "Unsupported request fields."}, status=400)

    owner_sub = getattr(request.user, "sub", None)
    if not isinstance(owner_sub, str) or not owner_sub.strip() or len(owner_sub) > 120:
        return Response({"detail": "Invalid authenticated identity."}, status=403)

    question = request.data.get(
        "question",
        "",
    )

    if not isinstance(question, str):

        return Response(
            {"detail": "Question must be text."},
            status=400,
        )

    question = question.strip()

    if not 2 <= len(question) <= 1000:

        return Response(
            {
                "detail":
                    "Question must contain 2-1000 characters."
            },
            status=400,
        )

    provider = request.data.get(
        "provider",
        "ollama",
    )

    if provider != "ollama":

        return Response(
            {
                "detail":
                    "Benchmarks currently support Ollama only."
            },
            status=400,
        )

    reverse_order = request.data.get(
        "reverse_order",
        False,
    )

    if not isinstance(reverse_order, bool):

        return Response(
            {"detail": "Invalid execution order."},
            status=400,
        )

    engines = request.data.get(
        "engines",
        list(DEFAULT_BENCHMARK_ENGINES),
    )
    order = request.data.get("order", "reverse" if reverse_order else "normal")
    try:
        validate_selection(engines, order)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)

    try:

        result = run_comparison(
            question=question,
            owner_sub=owner_sub,
            provider=provider,
            reverse_order=reverse_order,
            engines=engines,
            order=order,
        )

        return Response(result)

    except Exception as exc:

        logger.warning(
            "Framework benchmark failed: %s",
            type(exc).__name__,
        )

        return Response(
            {
                "detail":
                    "Benchmark failed. Check backend logs."
            },
            status=503,
        )


@api_view(["GET"])
@authentication_classes([KeycloakJWTAuthentication])
@permission_classes([IsAuthenticated])
def reliability_reports(request):
    """The newest report of each kind. They cover synthetic questions only, so every signed-in person may read them."""
    from knowledge.models import ReliabilityRun
    from knowledge.reliability_sets import NAMES
    newest = {kind: ReliabilityRun.objects.filter(kind=kind).order_by("-id").first() for kind in ("live", "human")}
    shown = lambda row: row and {k: v for k, v in row.report.items() if k != "details"}
    # Results on questions used while building say little about new ones, so each set is shown on its own.
    sets = {name: shown(ReliabilityRun.objects.filter(kind="live", report__settings__question_set=name).order_by("-id").first()) for name in NAMES}
    return Response({**{kind: shown(row) for kind, row in newest.items()}, "sets": {name: row for name, row in sets.items() if row}})
