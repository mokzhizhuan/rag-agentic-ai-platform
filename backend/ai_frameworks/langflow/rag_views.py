from core.quotas import limit_inflight
from datetime import datetime, timezone
from time import perf_counter
from ai_frameworks.observability.recorder import record
import logging
import os

from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.authentication import KeycloakJWTAuthentication
from knowledge.retrieval import RetrievalError

from .rag import answer_with_langflow

from .exceptions import (
    LangflowError,
    LangflowDisabledError,
    LangflowTimeoutError,
)


logger = logging.getLogger(__name__)


def is_rag_api_enabled() -> bool:
    """Keep private-document generation disabled by default."""

    return (
        os.getenv(
            "LANGFLOW_RAG_API_ENABLED",
            "false",
        ).strip().lower() == "true"
    )


@api_view(["POST"])
@authentication_classes(
    [KeycloakJWTAuthentication]
)
@permission_classes([IsAuthenticated])
@limit_inflight('chat', 'CHAT_ACTIVE', 'CHAT_GLOBAL_ACTIVE')
def run_rag_workflow(request):

    # 1. Validate the request structure.
    if not isinstance(request.data, dict):
        return Response(
            {"detail": "Invalid request body."},
            status=400,
        )

    # 2. Only accept the question from the client.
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

    # 3. Obtain the owner from the validated JWT.
    owner_sub = getattr(
        request.user,
        "sub",
        None,
    )

    if (
        not isinstance(owner_sub, str)
        or not owner_sub.strip()
    ):
        return Response(
            {"detail": "Invalid authenticated identity."},
            status=403,
        )

    # 4. Prevent real document generation until
    # privacy and retention checks are completed.
    if not is_rag_api_enabled():
        return Response(
            {"detail": "Langflow RAG API is disabled."},
            status=503,
        )

    # 5. Execute owner-isolated RAG.
    started = datetime.now(timezone.utc)
    clock = perf_counter()
    metadata = {"engine": "langflow", "provider": "ollama", "route": "knowledge_search", "status": "error"}
    try:
        result = answer_with_langflow(
            question,
            owner_sub,
        )

        response = Response(result)
        metrics = result.get("metrics", {})
        if isinstance(metrics, dict):
            for field in ("retrieval_ms", "generation_ms", "retrieved_chunks"):
                metadata[field] = metrics.get(field)
        metadata["status"] = "success"
        return response

    except LangflowDisabledError:
        return Response(
            {"detail": "Langflow integration is disabled."},
            status=503,
        )

    except LangflowTimeoutError:
        return Response(
            {"detail": "Langflow execution timed out."},
            status=504,
        )

    except (
        RetrievalError,
        LangflowError,
        ValueError,
    ) as exc:

        logger.warning(
            "Langflow RAG execution failed: %s",
            type(exc).__name__,
        )

        return Response(
            {"detail": "Langflow RAG execution failed."},
            status=503,
        )
    finally:
        record(owner_sub, "chat", started, clock, metadata)
