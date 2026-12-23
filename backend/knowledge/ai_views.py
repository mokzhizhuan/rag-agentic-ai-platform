import logging
from time import perf_counter

from core.authentication import KeycloakJWTAuthentication
from core.quotas import limit_inflight
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import ai_observability, ai_search
from .retrieval import RetrievalError

log = logging.getLogger(__name__)


@api_view(["POST"])
@authentication_classes([KeycloakJWTAuthentication])
@permission_classes([IsAuthenticated])
@limit_inflight("benchmark", "BENCHMARK_ACTIVE", "BENCHMARK_GLOBAL_ACTIVE")
def search(request):
    owner = getattr(request.user, "sub", None)
    if not isinstance(owner, str) or not owner.strip() or len(owner) > 120:
        return Response(status=403)
    start = perf_counter()
    try:
        result = ai_search.run(request.data, owner)
        ai_observability.record(owner, request.data["question"].strip(), result, (perf_counter() - start) * 1000)
        return Response(result, headers={"Cache-Control": "no-store"})
    except (ValueError, RetrievalError):
        return Response({"detail": "Check the question, documents and local model configuration."}, status=400)
    except Exception as exc:
        log.warning("AI search failed: %s", type(exc).__name__)
        ai_observability.record_failure(owner, request.data["mode"], request.data["question"].strip(),
                                        (perf_counter() - start) * 1000)
        return Response({"detail": "AI search unavailable."}, status=503)


@api_view(["GET"])
@authentication_classes([KeycloakJWTAuthentication])
@permission_classes([IsAuthenticated])
def metrics(request):
    owner = getattr(request.user, "sub", None)
    if not isinstance(owner, str) or not owner.strip() or len(owner) > 120:
        return Response(status=403)
    days = request.query_params.get("days", "7")
    if set(request.query_params) - {"days"} or len(days) > 2 or not days.isascii() or not days.isdecimal() or not 1 <= int(days) <= 90:
        return Response({"detail": "days must be between 1 and 90."}, status=400)
    return Response(ai_observability.summarize(owner, int(days)), headers={"Cache-Control": "no-store"})
