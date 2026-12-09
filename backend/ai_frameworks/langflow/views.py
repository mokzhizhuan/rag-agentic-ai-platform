from core.quotas import limit_inflight
import logging

from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.authentication import (
    KeycloakJWTAuthentication,
)

from .client import run_langflow

from .exceptions import (
    LangflowError,
    LangflowDisabledError,
    LangflowTimeoutError,
)


logger = logging.getLogger(__name__)


@api_view(["POST"])
@authentication_classes(
    [KeycloakJWTAuthentication]
)
@permission_classes([IsAuthenticated])
@limit_inflight('chat', 'CHAT_ACTIVE', 'CHAT_GLOBAL_ACTIVE')
def run_workflow(request):

    if not isinstance(request.data, dict):
        return Response(
            {"detail": "Invalid request body."},
            status=400,
        )

    # Only the question is accepted from the client.
    allowed_fields = {"question"}

    if set(request.data.keys()) - allowed_fields:
        return Response(
            {"detail": "Unsupported request fields."},
            status=400,
        )

    question = request.data.get(
        "question", ""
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

    try:
        result = run_langflow(question)

        return Response(result)

    except LangflowDisabledError:
        return Response(
            {
                "detail":
                    "Langflow integration is disabled."
            },
            status=503,
        )

    except LangflowTimeoutError:
        return Response(
            {
                "detail":
                    "Langflow execution timed out."
            },
            status=504,
        )

    except LangflowError as exc:

        logger.warning(
            "Langflow execution failed: %s",
            type(exc).__name__,
        )

        return Response(
            {
                "detail":
                    "Langflow execution failed."
            },
            status=503,
        )