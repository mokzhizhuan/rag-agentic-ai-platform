"""Authenticated, retrieval-only lab endpoint; never accept a client owner ID."""
from core.quotas import limit_inflight
import logging

from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from core.authentication import KeycloakJWTAuthentication
from .comparison import compare_retrieval, normalize_request

log = logging.getLogger(__name__)


@api_view(['POST'])
@authentication_classes([KeycloakJWTAuthentication])
@permission_classes([IsAuthenticated])
@limit_inflight('benchmark', 'BENCHMARK_ACTIVE', 'BENCHMARK_GLOBAL_ACTIVE')
def retrieval_comparison(request):
    owner = getattr(request.user, 'sub', None)
    if not isinstance(owner, str) or not owner.strip() or len(owner) > 120:
        return Response({'detail': 'Invalid authenticated identity.'}, status=403)
    try:
        data = normalize_request(request.data)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    from .document_scope import DocumentScopeError
    from .comparison import LocalProviderRequired
    try:
        result = compare_retrieval(data, owner)
    except DocumentScopeError:
        return Response({'detail': 'Document scope contains unavailable or invalid documents.'}, status=400)
    except LocalProviderRequired as exc:
        return Response({'detail': str(exc)}, status=400)
    except Exception as exc:
        log.warning('Retrieval comparison failed: %s', type(exc).__name__)
        return Response({'detail': 'Retrieval comparison failed. Check backend logs.'}, status=503)
    response = Response(result)
    response['Cache-Control'] = 'no-store'
    return response
