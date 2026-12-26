"""Roles through the real API and the real workers, with enforcement on."""
from io import StringIO
from time import time
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from artifacts.jobs import GenerationJob
from chat.durable_models import AgentRun
from chat.models import ChatMessage
from core import access
from core.authentication import TokenUser
from core.models import AccessGrant
from core.rbac_policy import ROLES, ROUTES, capabilities, decision, workflow_requirements
from knowledge.models import KnowledgeDocument

ASK = dict(question="What is the price?", mode="rag", engine="custom", provider="ollama", retrieval_profile="research")


def person(sub="person-a", roles=("rag-user",), at=None, **claims):
    return TokenUser({"sub": sub, "iat": at or int(time()), "realm_access": {"roles": list(roles)}, **claims})


class PolicyTests(SimpleTestCase):
    def test_unknown_things_are_refused(self):
        for route, method, roles in (("api/new/", "GET", ["rag-admin"]), ("api/artifacts/", "PUT", ["rag-admin"]),
                                     ("api/artifacts/", "GET", ["made-up"]), ("api/artifacts/", "GET", "rag-admin"), ("api/artifacts/", "GET", None),
                                     ("api/artifacts/", "GET", [["rag-admin"]])):
            self.assertFalse(decision(route, method, True, roles)[0], (route, method, roles))
        self.assertFalse(decision("api/artifacts/", "GET", False, ["rag-admin"])[0])
        self.assertTrue(decision("api/health/live/", "HEAD", False, [])[0])

    def test_every_rule_names_a_capability_some_role_has(self):
        known = capabilities(list(ROLES)) | {"public", "authenticated"}
        self.assertEqual({c for r in ROUTES.values() for c in r["methods"].values()} - known, set())
        self.assertEqual({r for r, v in ROUTES.items() if "public" in v["methods"].values()}, {"api/health/", "api/health/live/", "api/health/ready/"})
        self.assertLessEqual(workflow_requirements(["retrieve", "synthesize", "approve", "evaluate", "tool", "artifact"]), capabilities(["rag-user"]))

    def test_a_server_never_starts_without_enforcement_by_accident(self):
        self.assertEqual(access.read_mode({}, public=True), "enforce")
        isolated = dict(RAG_ACCESS_MODE="shadow", RAG_ISOLATED_DEVELOPMENT="1")
        self.assertEqual(access.read_mode(isolated, public=False), "shadow")
        for env, public in ((isolated, True), (dict(RAG_ACCESS_MODE="shadow"), False), (dict(RAG_ACCESS_MODE="off"), False)):
            with self.assertRaises(ImproperlyConfigured):
                access.read_mode(env, public=public)

    def test_only_these_tests_run_without_enforcement(self):
        import re
        from pathlib import Path
        found = [name for file in Path(__file__).resolve().parents[1].rglob("*test*.py") for name in re.findall(r"@shadow_only\n(?:    @.*\n)*    def (\w+)", file.read_text("utf-8"))]
        self.assertEqual(sorted(found), [
            "test_a_removed_role_ends_access_everywhere_at_once", "test_fail_closed_without_leaking_database_error", "test_invalid_authenticated_subject",
            "test_keeping_documents_needs_current_access", "test_the_roles_of_the_current_request_count_at_once", "test_two_people_never_share_a_connection_or_its_documents"])


    def test_a_route_without_a_rule_stops_the_start(self):
        from django.urls import path
        from core.rbac import install_permissions
        from core.views import me
        for patterns in ([path("api/forgotten/", me)], [path("api/plain/", lambda request: None)]):
            with self.assertRaises(RuntimeError):
                install_permissions(patterns)


@override_settings(RAG_ACCESS_MODE="enforce")
class ApiTests(TestCase):
    def setUp(self):
        self.client = APIClient(raise_request_exception=False)
        p = patch.dict("os.environ", OLLAMA_EMBED_MODEL="test"); p.start(); self.addCleanup(p.stop)
        for target in ("requests.sessions.Session.request", "celery.app.task.Task.apply_async"):
            p = patch(target, side_effect=RuntimeError("blocked in this test")); p.start(); self.addCleanup(p.stop)

    def call(self, user, route, method="get", data=None):
        self.client.force_authenticate(user)
        return getattr(self.client, method)("/" + route, *([data, "json"] if data is not None else []))

    def test_each_kind_of_person(self):
        plain = [(route, method) for route, row in ROUTES.items() if "<" not in route for method in row["methods"] if method == "GET"]
        allowed = {}
        for who, user in dict(nobody=None, no_role=person(roles=["offline_access"]), user=person(), admin=person("boss", ["rag-admin"]),
                              auditor=person("audit", ["rag-auditor"]), service=person("robot", ["rag-admin"], client_id="robot"),
                              account=person("robot2", ["rag-admin"], preferred_username="service-account-x")).items():
            allowed[who] = {route for route, method in plain if self.call(user, route).status_code not in (401, 403)}
        public = {"api/health/", "api/health/live/", "api/health/ready/"}
        self.assertEqual(allowed["nobody"], public)
        self.assertEqual(allowed["service"], public)
        self.assertEqual(allowed["account"], public)
        self.assertEqual(allowed["no_role"], {r for r, row in ROUTES.items() if "<" not in r and row["methods"].get("GET") in ("public", "authenticated")})
        self.assertEqual(allowed["admin"], {r for r, _ in plain})
        self.assertLessEqual({"api/knowledge/documents/", "api/chat/conversations/", "api/chat/memories/", "api/artifacts/", "api/workflows/runs/",
                              "api/chat/agent-runs/", "api/connectors/", "api/benchmarks/reliability/"}, allowed["user"])
        self.assertFalse({"api/evaluation/", "api/observability/", "api/diagnostics/system-readiness/", "api/lifecycle/summary/"} & allowed["user"])
        self.assertFalse({"api/knowledge/documents/", "api/chat/conversations/", "api/artifacts/"} & allowed["auditor"])
        for route in ("api/knowledge/ai-search/", "api/langflow/run/", "api/benchmarks/compare/", "api/evaluation/quality/jobs/"):
            self.assertEqual(self.call(person(), route, "post", {}).status_code, 403, route)

    def test_an_administrator_cannot_open_private_content(self):
        doc = KnowledgeDocument.objects.create(owner_sub="person-a", filename="private.txt", byte_size=1, status="ready", embedding_provider="ollama", embedding_model="test")
        self.assertEqual(self.call(person(), f"api/knowledge/documents/{doc.pk}/").status_code, 200)
        for method in ("get", "delete"):
            self.assertEqual(self.call(person("boss", ["rag-admin"]), f"api/knowledge/documents/{doc.pk}/", method).status_code, 404)

    def test_the_interface_is_told_the_same(self):
        mine = self.call(person(roles=["rag-user", "uma_authorization"]), "api/auth/me/").data["rbac"]
        self.assertEqual((mine["mode"], mine["live_enforcement"], mine["roles"]), ("enforced", True, ["rag-user"]))
        self.assertNotIn("engineering", mine["permissions"])

    def test_revoking_ends_the_current_sign_in(self):
        now = int(time())
        old, new = person(at=now - 60), person(at=now + 60)
        self.assertEqual(self.call(old, "api/artifacts/").status_code, 200)
        call_command("access", revoke="person-a", stdout=StringIO())
        self.assertEqual(self.call(old, "api/artifacts/").status_code, 403)
        self.assertEqual(self.call(new, "api/artifacts/").status_code, 200)

    def test_a_request_in_flight_does_not_undo_a_revocation(self):
        stale = AccessGrant(subject="person-a", roles=[], confirmed_at="2020-01-01T00:00:00Z")
        access.revoke("person-a")
        with patch("core.models.AccessGrant.objects.filter") as seen_before:   # What this request read before the revocation.
            seen_before.return_value.first.side_effect = lambda: None if not stale.roles else stale
            self.assertIsNone(access.admit(person(at=int(time()) - 5)))
        self.assertTrue(AccessGrant.objects.get().revoked_at)

    def test_an_older_sign_in_does_not_bring_a_role_back(self):
        now = int(time())
        both, less = lambda: person(roles=["rag-user", "rag-ai-engineer"], at=now - 60), person(at=now)
        self.assertEqual(self.call(both(), "api/evaluation/").status_code, 200)
        self.assertEqual(self.call(less, "api/evaluation/").status_code, 403)
        self.assertEqual(self.call(both(), "api/evaluation/").status_code, 403)
        self.assertEqual(self.call(both(), "api/artifacts/").status_code, 200)

    def test_a_failed_check_lets_nobody_in(self):
        with patch("core.access.admit", side_effect=RuntimeError("database gone")):
            self.assertEqual(self.call(person(), "api/artifacts/").status_code, 500)

    def test_an_answer_is_withheld_when_access_ends_while_it_is_written(self):
        def slow(question, owner):
            yield "status", "Searching your documents..."
            access.revoke("person-a")
            yield "result", dict(answer="The price is SGD 5. [1]", sources=[], status="answered", usage=None, retrieved=1)
        with patch("knowledge.research_chat.stream", slow):
            body = b"".join(self.call(person(at=int(time()) - 5), "api/chat/ask-stream/", "post", ASK).streaming_content).decode()
        self.assertIn("access_revoked", body)
        self.assertNotIn("SGD 5", body)
        self.assertFalse(ChatMessage.objects.exists())

    def test_the_preflight_wants_an_administrator(self):
        self.call(person(), "api/artifacts/")
        with self.assertRaisesRegex(CommandError, "administrator"):
            call_command("access", stdout=StringIO())
        self.call(person("boss", ["rag-admin"]), "api/artifacts/")
        out = StringIO(); call_command("access", stdout=out)
        self.assertIn("rag-user: 1", out.getvalue())
        self.assertNotIn("person-a", out.getvalue())


@override_settings(RAG_ACCESS_MODE="enforce")
class WorkerTests(TestCase):
    """Work that was accepted earlier must not outlive the access it was accepted with."""

    def grant(self, *roles):
        access.admit(person(roles=roles))

    def run_research(self, during=lambda: None):
        from chat import durable_execution
        run = AgentRun.objects.create(owner_sub="person-a", request_id=uuid4(), objective="What is the price?", mode="research", status="queued")

        def finish_with_answer(run_id):
            during()
            durable_execution.finish(AgentRun.objects.get(pk=run_id), "completed", state=dict(answer="SGD 5", sources=[], retrieved=1))
        with patch("chat.research_execution.drive_research", finish_with_answer):
            durable_execution.process_one()
        run.refresh_from_db()
        return run.status, run.error_code, run.answer

    def test_an_agent_run(self):
        self.grant("rag-user")
        self.assertEqual(self.run_research(), ("completed", "", "SGD 5"))
        self.assertEqual(self.run_research(lambda: access.revoke("person-a")), ("failed", "access_revoked", ""))
        self.assertEqual(self.run_research(), ("failed", "access_revoked", ""))

    def test_a_removed_role_or_an_unknown_or_forgotten_person(self):
        self.assertEqual(access.problem("stranger", "chat"), "access_revoked")
        self.grant("rag-content-creator")
        self.assertEqual(access.problem("person-a", "artifact.write"), "")
        self.assertEqual(access.problem("person-a", "knowledge.read"), "access_revoked")
        AccessGrant.objects.update(confirmed_at="2020-01-01T00:00:00Z")
        self.assertEqual(access.problem("person-a", "artifact.write"), "access_revoked")

    def test_roles_from_a_backup_start_no_work(self):
        self.grant("rag-user")
        out, err = StringIO(), StringIO()
        call_command("check_restore", stdout=out, stderr=err)
        self.assertIn("--forget-all", err.getvalue())
        call_command("access", forget_all=True, stdout=out)
        self.assertEqual(self.run_research(), ("failed", "access_revoked", ""))

    def test_a_stored_file_job(self):
        from artifacts.management.commands import generation_worker
        made = []

        def generate(*args, **kwargs):
            made.append(1)
            raise ValueError("stop here")
        for roles, runs in ((("rag-user",), 1), (("rag-auditor",), 0)):
            made.clear()
            AccessGrant.objects.all().delete()
            self.grant(*roles)
            job = GenerationJob.objects.create(owner_sub="person-a", prompt="Write a short note", provider="ollama", output_format="txt")
            with patch("artifacts.views.generate_artifact", generate, create=True), patch("artifacts.views._generate", generate, create=True):
                generation_worker.process_one()
            job.refresh_from_db()
            self.assertEqual(job.status, "failed")
            self.assertEqual("does not have the role" in job.error, not runs, job.error)
