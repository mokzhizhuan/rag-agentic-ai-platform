"""Local tools over the real MCP protocol: a child process, the official SDK and real PostgreSQL.

Only tests that say "stand-in" replace the call. Nothing here leaves the machine.
"""
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.authentication import TokenUser
from enterprise_workflows import tool_requests
from enterprise_workflows.mcp_tools import catalog, client
from enterprise_workflows.models import ToolDraft, ToolRequest
from knowledge.models import KnowledgeDocument

URL = "/api/workflows/tools/"
DRAFT = {"title": "Pump order", "body": "Order two HP-200 pumps.\n次の月に確認。"}


class CatalogTests(SimpleTestCase):
    def test_arguments_must_match_the_schema(self):
        for tool, arguments in (("create_draft", {"title": "x"}), ("create_draft", {**DRAFT, "to": "a@example.com"}),
                                ("create_draft", {**DRAFT, "url": "http://169.254.169.254/"}), ("shell", {}),
                                ("create_draft", {"title": "x", "body": "b" * 4001}), ("library_overview", {"limit": 21}),
                                ("library_overview", {"limit": True}), ("create_draft", {"title": "a\u202eb", "body": "x"}),
                                ("create_draft", {"title": "x", "body": "Bearer abcdefghijklmnopqrstuvwxyz"})):
            with self.subTest(tool=tool, arguments=arguments), self.assertRaises(ValueError):
                catalog.clean_arguments(tool, arguments)

    def test_no_tool_takes_an_address_a_command_or_a_path(self):
        for name, tool in catalog.TOOLS.items():
            self.assertFalse(catalog.definition(name)["annotations"]["openWorldHint"])
            self.assertFalse(set(tool.arguments["properties"]) & {"url", "uri", "host", "path", "command", "server"})

    def test_results_are_limited(self):
        row = {"document_id": 1, "filename": "f" * 255, "status": "ready", "passages": 1}
        with self.assertRaises(ValueError):
            catalog.clean_result("library_overview", {"total": 21, "documents": [row] * 21})
        with patch.object(catalog, "MAX_RESULT", 100), self.assertRaises(ValueError):
            catalog.clean_result("library_overview", {"total": 1, "documents": [row]})

    def test_version_follows_the_definition(self):
        before = catalog.version("create_draft")
        with patch.dict(catalog.TOOLS["create_draft"].arguments["properties"], title={"type": "string"}):
            self.assertNotEqual(catalog.version("create_draft"), before)


class ToolCase(TransactionTestCase):
    def setUp(self):
        self.settings_for("library_overview=*;create_draft=*")
        self.client, self.other = self.person("owner-a"), self.person("owner-b")

    def settings_for(self, tools, approvers=""):
        p = patch.dict(os.environ, RAG_MCP_TOOLS=tools, RAG_MCP_APPROVERS=approvers)
        p.start(); self.addCleanup(p.stop)

    def person(self, sub, *roles):
        api = APIClient()
        api.force_authenticate(user=TokenUser({"sub": sub, "realm_access": {"roles": list(roles)}}))
        return api

    def ask(self, tool="create_draft", arguments=None, who=None, request_id=None):
        return (who or self.client).post(URL + "requests/", {
            "request_id": str(request_id or uuid4()), "tool": tool, "arguments": DRAFT if arguments is None else arguments}, format="json")

    def decide(self, row, decision="approve", who=None, digest=None):
        return (who or self.client).post(f"{URL}requests/{row['id']}/decision/",
                                         {"decision": decision, "digest": digest or row["digest"]}, format="json")


class RealProtocolTests(ToolCase):
    def test_reading_shows_only_the_owners_documents(self):
        for owner, name in (("owner-a", "pump-manual.pdf"), ("owner-a", "prices.txt"), ("owner-b", "secret-pump.pdf")):
            KnowledgeDocument.objects.create(owner_sub=owner, filename=name, byte_size=1, status="ready", chunk_count=2)
        done = self.ask("library_overview", {"contains": "pump"})
        self.assertEqual((done.status_code, done.data["status"]), (201, "completed"), done.data)
        self.assertEqual([d["filename"] for d in done.data["result"]["documents"]], ["pump-manual.pdf"])
        self.assertEqual((done.data["exchange"]["server"], done.data["exchange"]["sdk"]), ("rag-workspace-tools", "2.4.1"))
        self.assertTrue(done.data["exchange"]["protocol"])

    def test_a_draft_is_saved_once_and_only_after_approval(self):
        asked = self.ask()
        self.assertEqual((asked.data["status"], ToolDraft.objects.count()), ("pending", 0))
        done = self.decide(asked.data)
        self.assertEqual((done.status_code, done.data["status"], done.data["draft"]), (200, "completed", DRAFT), done.data)
        self.assertEqual(self.decide(asked.data).status_code, 409)
        self.assertEqual(ToolDraft.objects.count(), 1)

    def test_the_tool_itself_refuses_a_request_that_is_not_running(self):
        asked = self.ask()
        with self.assertRaises(client.ToolError) as caught:
            client.call_tool("create_draft", DRAFT, "owner-a", asked.data["id"])
        self.assertEqual((caught.exception.code, ToolDraft.objects.count()), ("tool_failed", 0))

    def test_the_tool_itself_refuses_other_arguments_and_other_owners(self):
        asked = self.ask()
        ToolRequest.objects.update(status="running", started_at=timezone.now())
        for arguments, owner in (({**DRAFT, "body": "changed"}, "owner-a"), (DRAFT, "owner-b")):
            with self.assertRaises(client.ToolError):
                client.call_tool("create_draft", arguments, owner, asked.data["id"])
        self.assertEqual(ToolDraft.objects.count(), 0)

    def test_two_approvals_at_once_make_one_draft(self):
        asked = self.ask().data

        def approve(_):
            try:
                return self.decide(asked, who=self.person("owner-a")).status_code
            finally:
                connection.close()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(approve, range(2))), [200, 409])
        self.assertEqual(ToolDraft.objects.count(), 1)

    def test_a_timeout_before_the_call_is_a_plain_failure(self):
        with patch.object(client, "TIMEOUT", .05):
            done = self.decide(self.ask().data)
        self.assertEqual((done.data["status"], done.data["error_code"], ToolDraft.objects.count()), ("failed", "tool_timeout", 0))


class ApprovalTests(ToolCase):
    """The call is a stand-in: these tests are about what is allowed to reach it."""

    def setUp(self):
        super().setUp()
        self.calls = []
        p = patch.object(client, "call_tool", side_effect=self.stand_in); p.start(); self.addCleanup(p.stop)

    def stand_in(self, name, arguments, owner, request_id):
        self.calls.append(str(request_id))
        return ({"draft_id": 1, "created": True}, {}) if name == "create_draft" else ({"total": 0, "documents": []}, {})

    def test_off_by_default_and_limited_to_listed_people(self):
        for rule, status in (("", 403), ("library_overview=*", 403), ("create_draft=editor", 403),
                             ("create_draft=user:owner-b", 403), ("create_draft=editor|user:owner-a", 201)):
            self.settings_for(rule)
            self.assertEqual(self.ask().status_code, status, rule)
        self.settings_for("create_draft=editor")
        self.assertEqual(self.ask(who=self.person("owner-c", "editor")).status_code, 201)
        self.settings_for("")
        self.assertEqual(self.client.get(URL).data["enabled"], False)

    def test_losing_access_after_asking_stops_the_run(self):
        asked = self.ask().data
        self.settings_for("library_overview=*")
        done = self.decide(asked)
        self.assertEqual((done.data["status"], done.data["error_code"], self.calls), ("failed", "tool_not_allowed", []))

    def test_changed_payload_is_refused(self):
        asked = self.ask().data
        self.assertEqual(self.decide(asked, digest="0" * 64).data["code"], "request_changed")
        for change in (dict(arguments={**DRAFT, "body": "Pay someone else"}), dict(expires_at=timezone.now() + timedelta(days=9)),
                       dict(tool_version="1-000000000000")):
            row = self.ask().data
            ToolRequest.objects.filter(pk=row["id"]).update(**change)
            self.assertEqual(self.decide(row).data["code"], "request_changed", change)
        self.assertEqual(self.calls, [])

    def test_a_new_tool_version_needs_a_new_approval(self):
        asked = self.ask().data
        with patch.object(tool_requests, "version", return_value="2-ffffffffffff"):
            done = self.decide(asked)
        self.assertEqual((done.data["error_code"], self.calls), ("tool_changed", []))

    def test_a_forged_approval_does_not_run(self):
        asked = self.ask().data
        ToolRequest.objects.filter(pk=asked["id"]).update(status="approved", decided_by="owner-a", decided_at=timezone.now(), approval_digest="f" * 64)
        self.assertEqual((tool_requests.run(asked["id"]).error_code, self.calls), ("approval_invalid", []))

    def test_expiry(self):
        asked = self.ask().data
        with patch.object(tool_requests.timezone, "now", return_value=timezone.now() + timedelta(minutes=16)):
            self.assertEqual(self.decide(asked).data["code"], "request_expired")
        self.assertEqual((ToolRequest.objects.get().status, self.calls), ("expired", []))

    def test_request_ids_work_once(self):
        key = uuid4()
        first, again = self.ask(request_id=key), self.ask(request_id=key)
        self.assertEqual((first.status_code, again.status_code, again.data["id"]), (201, 200, first.data["id"]))
        self.assertEqual(self.ask(request_id=key, arguments={**DRAFT, "title": "Other"}).data["code"], "request_id_used")
        self.assertEqual(self.ask(request_id=key, who=self.other).data["code"], "request_id_used")
        self.decide(first.data)
        self.ask(request_id=key)
        self.assertEqual(len(self.calls), 1)

    def test_other_people_see_and_do_nothing(self):
        asked = self.ask().data
        self.assertEqual(self.other.get(URL).data["requests"], [])
        self.assertEqual(self.decide(asked, who=self.other).status_code, 404)
        self.assertEqual(self.other.post(f"{URL}requests/{asked['id']}/reconcile/").status_code, 404)
        self.assertEqual(self.other.delete(f"{URL}requests/{asked['id']}/").status_code, 404)

    def test_separate_approver(self):
        self.settings_for("create_draft=*", "tool-approver")
        asked, approver = self.ask().data, self.person("owner-b", "tool-approver")
        self.assertFalse(asked["can_decide"])
        self.assertEqual(self.decide(asked).data["code"], "approver_not_allowed")
        self.assertEqual(self.decide(asked, who=self.other).status_code, 404)
        self.assertEqual([r["can_decide"] for r in approver.get(URL).data["requests"]], [True])
        done = self.decide(asked, who=approver)
        self.assertEqual((done.data["status"], done.data["result"], done.data["draft"]), ("completed", None, None))
        own = self.ask(who=approver).data
        self.assertEqual(self.decide(own, who=approver).data["code"], "approver_not_allowed")

    def test_rejecting(self):
        self.assertEqual((self.decide(self.ask().data, "reject").data["status"], self.calls), ("rejected", []))

    def test_open_requests_are_limited(self):
        self.assertEqual([self.ask().status_code for _ in range(6)], [201] * 5 + [429])

    def test_trail_and_log_hold_no_content_or_identity(self):
        with self.assertLogs("rag.operations", logging.INFO) as log:
            self.decide(self.ask().data)
        trail = json.dumps(ToolRequest.objects.get().events) + "\n".join(log.output)
        for private in ("Pump", "HP-200", "owner-a"):
            self.assertNotIn(private, trail)
        self.assertIn("tool.completed", trail)


class ReconciliationTests(ToolCase):
    """The reply is lost by a stand-in; the draft itself is real."""

    def lose_reply(self, saved):
        real = client.call_tool

        def lost(*args):
            if saved:
                real(*args)
            raise client.ToolError("tool_timeout", sent=True)
        asked = self.ask().data
        with patch.object(client, "call_tool", side_effect=lost):
            done = self.decide(asked).data
        self.assertEqual((done["status"], done["can_check"]), ("uncertain", True))
        self.assertEqual(self.decide(asked).status_code, 409)
        return asked, self.client.post(f"{URL}requests/{asked['id']}/reconcile/").data

    def test_lost_reply_after_saving(self):
        _, checked = self.lose_reply(True)
        self.assertEqual((checked["status"], checked["draft"], ToolDraft.objects.count()), ("completed", DRAFT, 1))

    def test_lost_reply_without_saving(self):
        asked, checked = self.lose_reply(False)
        self.assertEqual((checked["status"], checked["error_code"], ToolDraft.objects.count()), ("failed", "not_applied", 0))
        with self.assertRaises(client.ToolError):  # a late tool process can no longer act
            client.call_tool("create_draft", DRAFT, "owner-a", asked["id"])
        self.assertEqual(ToolDraft.objects.count(), 0)

    def test_a_dead_web_process_can_be_settled(self):
        asked = self.ask().data
        ToolRequest.objects.update(status="running", started_at=timezone.now())
        url = f"{URL}requests/{asked['id']}/reconcile/"
        self.assertEqual(self.client.post(url).data["code"], "nothing_to_check")
        ToolRequest.objects.update(started_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.client.post(url).data["error_code"], "not_applied")
