from core.authentication import KeycloakJWTAuthentication
from core.quotas import limit_inflight
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .lab_service import evaluate
from .retrieval import RetrievalError


@api_view(["POST"])
@authentication_classes([KeycloakJWTAuthentication])
@permission_classes([IsAuthenticated])
@limit_inflight("benchmark", "BENCHMARK_ACTIVE", "BENCHMARK_GLOBAL_ACTIVE")
def research_lab(request):
    owner = getattr(request.user, "sub", None)
    if not isinstance(owner, str) or not owner.strip() or len(owner) > 120:
        return Response(status=403)
    try:
        return Response(evaluate(request.data, owner), headers={"Cache-Control": "no-store"})
    except (ValueError, RetrievalError):
        return Response({"detail": "Check selection and local embedding configuration."}, status=400)
    except Exception:
        return Response({"detail": "Research unavailable."}, status=503)
