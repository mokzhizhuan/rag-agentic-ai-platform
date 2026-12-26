
import json

from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from rest_framework.test import (
    APIRequestFactory,
    force_authenticate,
)

from ai_frameworks.observability.models import (
    Execution,
    ExecutionExport,
)

from ai_frameworks.observability.privacy import (
    sanitize_metadata,
)

from ai_frameworks.observability.views import (
    overview,
    export_run,
)

from ai_frameworks.observability.langsmith_tracer import (
    submit_trace,
)

from ai_frameworks.observability.langfuse_tracer import (
    submit_langfuse_trace,
)
from core.test_people import ADMIN, people


METADATA = {
    "engine": "llamaindex",
    "provider": "ollama",
    "route": "knowledge_search",
    "status": "success",
    "duration_ms": 849.26,
    "retrieval_ms": 103.03,
    "generation_ms": 746.10,
    "first_token_ms": 102.99,
    "retrieved_chunks": 2,
}


PRIVATE_FIELDS = {
    "question": "PRIVATE_QUESTION",
    "answer": "PRIVATE_ANSWER",
    "document": "PRIVATE_DOCUMENT",
    "filename": "PRIVATE_FILENAME",
    "owner_sub": "PRIVATE_OWNER",
    "api_key": "FAKE_SECRET",
    "access_token": "FAKE_TOKEN",
    "embedding": [0.1, 0.2],
}


@people()
class LlamaIndexObservabilityTests(TestCase):

    def setUp(self):

        self.factory = APIRequestFactory()

        self.run = Execution.objects.create(
            owner_sub="test-owner-a",
            source="benchmark",
            started_at=timezone.now(),
            ended_at=timezone.now(),
            metadata=METADATA,
            nodes=[],
        )

    def request(self, method, owner, data=None):

        request = getattr(self.factory, method)(
            "/api/observability/",
            data or {},
            format="json",
        )

        force_authenticate(
            request,
            user=SimpleNamespace(
                sub=owner,
                is_authenticated=True, roles=[ADMIN],
            ),
        )

        return request

    def test_llamaindex_metadata_preserved(self):

        safe = sanitize_metadata(METADATA)

        self.assertEqual(safe, METADATA)

    def test_private_fields_removed(self):

        safe = sanitize_metadata({
            **METADATA,
            **PRIVATE_FIELDS,
        })

        self.assertEqual(safe, METADATA)

        for field in PRIVATE_FIELDS:
            self.assertNotIn(field, safe)

    def test_owner_overview(self):

        response = overview(
            self.request("get", "test-owner-a")
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["runs"][0]["metadata"]["engine"],
            "llamaindex",
        )

    def test_cross_owner_overview(self):

        response = overview(
            self.request("get", "test-owner-b")
        )

        self.assertEqual(response.data["runs"], [])

    @patch(
        "ai_frameworks.observability.views."
        "is_tracing_enabled",
        return_value=True,
    )
    @patch(
        "ai_frameworks.observability.views."
        "get_tracing_config",
        return_value={"configured": True},
    )
    @patch(
        "ai_frameworks.observability.views."
        "submit_trace",
        return_value="00000000-0000-0000-0000-000000000022",
    )
    def test_langsmith_export(
        self, submit, config, enabled
    ):

        response = export_run(
            self.request(
                "post",
                "test-owner-a",
                {"confirm": True},
            ),
            self.run.pk,
            "langsmith",
        )

        self.assertEqual(response.status_code, 200)

        safe = submit.call_args.args[0]

        self.assertEqual(
            safe["engine"], "llamaindex"
        )

        self.assertEqual(
            safe["retrieved_chunks"], 2
        )

        self.assertEqual(
            ExecutionExport.objects.get(
                execution=self.run,
                provider="langsmith",
            ).export_state,
            "submitted",
        )

    @patch(
        "ai_frameworks.observability.views."
        "is_langfuse_enabled",
        return_value=True,
    )
    @patch(
        "ai_frameworks.observability.views."
        "get_langfuse_config",
        return_value={"configured": True},
    )
    @patch(
        "ai_frameworks.observability.views."
        "submit_langfuse_trace",
        return_value="a" * 32,
    )
    def test_langfuse_export(
        self, submit, config, enabled
    ):

        response = export_run(
            self.request(
                "post",
                "test-owner-a",
                {"confirm": True},
            ),
            self.run.pk,
            "langfuse",
        )

        self.assertEqual(response.status_code, 200)

        safe = submit.call_args.args[0]

        self.assertEqual(
            safe["engine"], "llamaindex"
        )

        self.assertEqual(
            ExecutionExport.objects.get(
                execution=self.run,
                provider="langfuse",
            ).export_state,
            "submitted",
        )

    @patch(
        "ai_frameworks.observability.langsmith_tracer."
        "is_tracing_enabled",
        return_value=True,
    )
    @patch(
        "ai_frameworks.observability.langsmith_tracer."
        "get_langsmith_api_key",
        return_value="fake-test-key",
    )
    @patch(
        "ai_frameworks.observability.langsmith_tracer.Client"
    )
    def test_langsmith_sdk_payload(
        self, client_class, key, enabled
    ):

        submit_trace(
            {**METADATA, **PRIVATE_FIELDS},
            self.run.started_at,
            self.run.ended_at,
        )

        client = client_class.return_value

        payload = client.create_run.call_args.kwargs

        self.assertEqual(payload["inputs"], {})
        self.assertEqual(payload["outputs"], {})

        self.assertEqual(
            payload["extra"]["metadata"],
            METADATA,
        )

        client.close.assert_called_once()

    @patch(
        "ai_frameworks.observability.langfuse_tracer."
        "is_langfuse_enabled",
        return_value=True,
    )
    @patch(
        "ai_frameworks.observability.langfuse_tracer."
        "subprocess.run"
    )
    def test_langfuse_subprocess_payload(
        self, process, enabled
    ):

        process.return_value = SimpleNamespace(
            stdout="a" * 32 + "\n"
        )

        trace_id = submit_langfuse_trace(
            {**METADATA, **PRIVATE_FIELDS},
            self.run.started_at,
            self.run.ended_at,
        )

        self.assertEqual(trace_id, "a" * 32)

        arguments = process.call_args.kwargs

        payload = json.loads(arguments["input"])

        self.assertEqual(
            payload["metadata"], METADATA
        )

        self.assertEqual(arguments["timeout"], 90)
        self.assertTrue(arguments["check"])
