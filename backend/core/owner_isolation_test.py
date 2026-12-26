"""Every registered API route, tried by another person and by an administrator, on real PostgreSQL.

One marker sits in every kind of record a person can own. A route added later is included
automatically; a route with an identifier nobody mapped here fails the test.
"""
import hashlib
import json
import re
import tempfile
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from artifacts.models import CharacterProfile, GeneratedArtifact, GenerationJob
from chat.models import (AgentApproval, AgentRun, ChatMessage, Conversation, ConversationFolder, UserMemory)
from core.authentication import TokenUser
from core.rbac_policy import ROLES, ROUTES
from ai_frameworks.evaluation.models import EvaluationRun, QualityDataset, QualityJob
from ai_frameworks.observability.models import Execution
from enterprise_workflows.models import ToolRequest, Workflow, WorkflowRun, WorkflowVersion
from connectors.models import Connection
from knowledge.models import AiAuditEvent, KnowledgeChunk, KnowledgeDocument

MARKER = "PRIVATE-MARKER-5521"
OWNER, OTHER = "owner-a", "person-b"


def person(sub, *roles):
    return TokenUser({"sub": sub, "realm_access": {"roles": list(roles)}})


SLOW = {"api/chat/ask/", "api/chat/ask-stream/", "api/langflow/run/", "api/langflow/rag/", "api/benchmarks/compare/"}


@override_settings(RAG_ACCESS_MODE="enforce")
class OwnerIsolationTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        media = override_settings(MEDIA_ROOT=folder.name); media.enable(); self.addCleanup(media.disable)
        # Nothing may leave the machine or start work while routes are probed.
        for target in ("requests.sessions.Session.request", "celery.app.task.Task.apply_async"):
            p = patch(target, side_effect=RuntimeError("blocked in this test")); p.start(); self.addCleanup(p.stop)
        p = patch.dict("os.environ", RAG_MCP_TOOLS="library_overview=*;create_draft=*", RAG_MCP_APPROVERS=""); p.start(); self.addCleanup(p.stop)
        now, digest = timezone.now(), hashlib.sha256(b"x").hexdigest()
        own = dict(owner_sub=OWNER)
        doc = KnowledgeDocument.objects.create(**own, filename=MARKER + ".txt", byte_size=5, status="ready", chunk_count=1,
                                               embedding_provider="ollama", embedding_model="test")
        doc.file.save("a.txt", ContentFile(MARKER.encode()))
        KnowledgeChunk.objects.create(document=doc, index=0, text=MARKER, embedding=[1.0] + [0.0] * 767)
        place = ConversationFolder.objects.create(**own, name=MARKER)
        talk = Conversation.objects.create(**own, title=MARKER, folder=place)
        ChatMessage.objects.create(conversation=talk, role="user", content=MARKER)
        memory = UserMemory.objects.create(**own, content=MARKER)
        run = AgentRun.objects.create(**own, request_id=uuid4(), objective=MARKER, status="waiting_approval", answer=MARKER)
        approval = AgentApproval.objects.create(run=run, tool="x", checkpoint_digest=digest, transport="t", expires_at=now + timedelta(hours=1))
        steps = {"schema": 1, "steps": ["retrieve", "synthesize"]}
        flow = Workflow.objects.create(**own, name=MARKER)
        version = WorkflowVersion.objects.create(workflow=flow, number=1, definition=steps, published=True)
        work = WorkflowRun.objects.create(**own, version=version, request_id=uuid4(), definition=steps, inputs={"question": MARKER},
                                          status="completed", answer=MARKER)
        tool = ToolRequest.objects.create(**own, id=uuid4(), tool="create_draft", tool_version="1", arguments={"title": MARKER, "body": MARKER},
                                          digest=digest, expires_at=now + timedelta(minutes=10))
        job = GenerationJob.objects.create(**own, prompt=MARKER, provider="ollama", output_format="txt", status="failed")
        made = GeneratedArtifact.objects.create(**own, prompt=MARKER, filename=MARKER + ".txt", format="txt", provider="ollama",
                                                content=ContentFile(MARKER.encode(), name="made.txt"), byte_size=len(MARKER))
        person = CharacterProfile.objects.create(**own, name=MARKER, image=ContentFile(b"x", name="face.png"))
        trace = Execution.objects.create(**own, source="chat", started_at=now, ended_at=now, metadata={"m": MARKER})
        score = EvaluationRun.objects.create(**own, name=MARKER, schema_version="1", bundle_sha256=digest)
        dataset = QualityDataset.objects.create(**own, number=1, name=MARKER, cases=[], digest=digest)
        quality = QualityJob.objects.create(**own, dataset=dataset, request_id=uuid4(), configuration={"m": MARKER})
        link = Connection.objects.create(**own, source="handbook", selection=[MARKER], confirmed_at=now)
        AiAuditEvent.objects.create(**own, created_at=now, action="answer", detail={"m": MARKER}, digest=digest)
        self.ids = {
            "api/artifacts/<int:pk>/": [dict(pk=made.pk)], "api/artifacts/characters/<int:pk>/": [dict(pk=person.pk)],
            "api/artifacts/jobs/<int:pk>/": [dict(pk=job.pk)], "api/chat/agent-runs/<uuid:run_id>/": [dict(run_id=run.pk, approval_id=approval.pk)],
            "api/chat/conversations/<int:pk>/": [dict(pk=talk.pk)], "api/chat/folders/<int:pk>/": [dict(pk=place.pk)],
            "api/chat/memories/<int:pk>/": [dict(pk=memory.pk)], "api/chat/organization/conversations/<int:pk>/": [dict(pk=talk.pk)],
            "api/connectors/<uuid:connection_id>/": [dict(connection_id=link.pk)],
            "api/evaluation/<int:pk>/": [dict(pk=score.pk)], "api/evaluation/quality/jobs/<uuid:job_id>/": [dict(job_id=quality.pk)],
            "api/evaluation/quality/review/<str:kind>/<uuid:run_id>/": [dict(kind="agent", run_id=run.pk), dict(kind="workflow", run_id=work.pk)],
            "api/knowledge/documents/<int:pk>/": [dict(pk=doc.pk, chunk_id=doc.chunks.first().pk)], "api/observability/<int:pk>/": [dict(pk=trace.pk, provider="langfuse")],
            "api/lifecycle/activities/<str:kind>/<str:ident>/": [
                dict(kind=k, ident=i.pk) for k, i in dict(workflow=work, generation=job, agent=run, approval=approval, quality=quality, ingestion=doc).items()],
            "api/quality-provenance/workflows/<uuid:ident>/": [dict(ident=work.pk)],
            "api/workflows/definitions/<uuid:workflow_id>/": [dict(workflow_id=flow.pk, number=1)],
            "api/workflows/tools/requests/<uuid:request_id>/": [dict(request_id=tool.pk)],
            "api/workflows/runs/<uuid:run_id>/": [dict(run_id=work.pk, approval_id=uuid4())],
        }
        self.client = APIClient(raise_request_exception=False)

    def paths(self, route):
        if "<" not in route:
            return ["/" + route]
        known = [ids for prefix, ids in self.ids.items() if route.startswith(prefix)]
        self.assertTrue(known, f"{route}: add its record to this test")
        return ["/" + re.sub(r"<\w+:(\w+)>", lambda m: str(values[m[1]]), route) for values in known[0]]

    @staticmethod
    def body(response):
        return b"".join(response.streaming_content) if response.streaming else response.content

    def snapshot(self):
        rows = {}
        for model in apps.get_models():
            if any(f.name == "owner_sub" for f in model._meta.fields):
                rows[model._meta.label] = sorted(json.dumps(r, default=str) for r in model.objects.filter(owner_sub=OWNER).values())
        return rows

    def test_the_owner_sees_the_marker(self):
        """Without this, an empty database would pass every check below."""
        self.client.force_authenticate(person(OWNER, *ROLES))
        for path in ("/api/knowledge/documents/", "/api/chat/conversations/", "/api/chat/memories/", "/api/artifacts/", "/api/workflows/definitions/",
                     "/api/workflows/tools/", "/api/evaluation/", *self.paths("api/chat/conversations/<int:pk>/"),
                     *self.paths("api/artifacts/<int:pk>/download/"), *self.paths("api/chat/agent-runs/<uuid:run_id>/")):
            self.assertIn(MARKER.encode(), self.body(self.client.get(path)), path)
        refused = {}
        for route, policy in ROUTES.items():
            if "<" in route and "GET" in policy["methods"]:
                refused.update({route: r.status_code for path in self.paths(route) if (r := self.client.get(path)).status_code >= 400})
        # The owner gets past the ownership check on all of these; the record itself lacks what the route needs
        # (an Office file, a project, checkpoint tables). Workflow files are covered in schema_five_integration_test.
        self.assertEqual(refused, {"api/artifacts/<int:pk>/preview/": 400, "api/artifacts/<int:pk>/validate-project/": 400,
                                   "api/chat/conversations/<int:pk>/checkpoints/": 500, "api/connectors/<uuid:connection_id>/files/": 404,
                                   "api/knowledge/documents/<int:pk>/passages/<int:chunk_id>/picture/": 404,  # A text file has no page to draw.
                                   "api/workflows/runs/<uuid:run_id>/artifact/": 404})

    def test_nobody_else_can_read_or_change_anything(self):
        before, probes = self.snapshot(), 0
        people = {"another person": person(OTHER, "rag-user"), "an administrator": person(OTHER + "-admin", *ROLES, "admin")}
        for who, user in people.items():
            self.client.force_authenticate(user)
            for route in ROUTES:
                for path in self.paths(route):
                    # Reads first, deletion last. Each route answers methods it lacks with 405.
                    for method in ("get", "post", "patch", "put", "delete"):
                        if method == "post" and route in SLOW:
                            continue
                        extra = {} if method == "get" else dict(data=dict(approve=True, approved=True, title="x", name="x", content="x"), format="json")
                        response = getattr(self.client, method)(path, **extra)
                        label = f"{who}: {method.upper()} {path} -> {response.status_code}"
                        self.assertNotIn(MARKER.encode(), self.body(response), label)
                        self.assertLess(response.status_code, 500, label)
                        if "<" in route:
                            self.assertGreaterEqual(response.status_code, 400, label)
                        probes += 1
        self.assertGreater(probes, 800)
        self.assertEqual(self.snapshot(), before)

    def test_every_owned_record_type_is_covered(self):
        empty = {m._meta.label for m in apps.get_models() if any(f.name == "owner_sub" for f in m._meta.fields)
                 and not m.objects.filter(owner_sub=OWNER).exists()}
        # Counters and settings without content, and records only reachable through a parent above.
        self.assertEqual(empty, {"knowledge.ModelUsage", "knowledge.ModelReservation", "knowledge.AiRun", "chat.MemoryPreference",
                                 "chat.SavedAttachment", "enterprise_workflows.ToolDraft"})

    def test_a_missing_or_forged_token_reads_nothing(self):
        self.client.force_authenticate(None)
        for headers in ({}, dict(HTTP_AUTHORIZATION="Bearer not.a.token")):
            for route, policy in ROUTES.items():
                if "public" in policy["methods"].values():
                    continue
                for path in self.paths(route):
                    response = self.client.get(path, **headers)
                    self.assertIn(response.status_code, (401, 403), path)
