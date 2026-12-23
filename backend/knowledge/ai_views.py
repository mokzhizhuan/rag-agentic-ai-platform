import logging

from core.authentication import KeycloakJWTAuthentication
from core.quotas import limit_inflight
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import ai_search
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
    try:
        return Response(ai_search.run(request.data, owner), headers={"Cache-Control": "no-store"})
    except (ValueError, RetrievalError):
        return Response({"detail": "Check the question, documents and local model configuration."}, status=400)
    except Exception as exc:
        log.warning("AI search failed: %s", type(exc).__name__)
        return Response({"detail": "AI search unavailable."}, status=503)
