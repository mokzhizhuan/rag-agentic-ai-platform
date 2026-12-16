"""Authenticated static AI capability discovery."""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ai_frameworks.capabilities import catalog


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ai_capabilities(request):
    response = Response(catalog())
    response["Cache-Control"] = "no-store"
    return response
