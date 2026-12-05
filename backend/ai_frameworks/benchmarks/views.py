
import logging

from rest_framework.decorators import (
    api_view,
    permission_classes,
)

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .runner import (
    run_comparison,
    validate_selection,
    DEFAULT_BENCHMARK_ENGINES,
)


logger = logging.getLogger(__name__)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def compare_frameworks(request):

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
            owner_sub=request.user.sub,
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
