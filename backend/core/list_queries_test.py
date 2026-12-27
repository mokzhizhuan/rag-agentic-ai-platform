"""Lists stay correct and cheap when a person has a lot. On real PostgreSQL."""
import time

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from chat.models import ChatMessage, Conversation
from core.authentication import TokenUser
from enterprise_workflows.models import Workflow, WorkflowVersion


@override_settings(RAG_ACCESS_MODE="enforce")
class ListTests(TestCase):
    def client_for(self, sub):
        client = APIClient()
        client.force_authenticate(user=TokenUser(dict(sub=sub, iat=int(time.time()), realm_access=dict(roles=["rag-user"]))))
        return client

    def test_a_long_conversation_opens_at_its_newest_messages(self):
        talk = Conversation.objects.create(owner_sub="a", title="t")
        ChatMessage.objects.bulk_create([ChatMessage(conversation=talk, role="assistant" if n % 2 else "user", content=str(n)) for n in range(260)])
        shown = [m["content"] for m in self.client_for("a").get(f"/api/chat/conversations/{talk.pk}/").json()["messages"]]
        self.assertEqual(shown, [str(n) for n in range(60, 260)])
        self.assertEqual(self.client_for("b").get(f"/api/chat/conversations/{talk.pk}/").status_code, 404)

    def test_many_workflows_cost_as_many_queries_as_two(self):
        def fill(count):
            for flow in Workflow.objects.bulk_create([Workflow(owner_sub="a", name=str(n)) for n in range(count)]):
                WorkflowVersion.objects.bulk_create([WorkflowVersion(workflow=flow, number=n, definition=dict(schema=1, steps=["retrieve", "synthesize"]), published=n == 1) for n in (1, 3, 2)])
        Workflow.objects.create(owner_sub="b", name="not yours")
        client = self.client_for("a")
        client.get("/api/workflows/definitions/")      # Records the sign-in once.
        fill(2)
        with self.assertNumQueries(3):
            client.get("/api/workflows/definitions/")
        fill(20)
        with self.assertNumQueries(3):
            found = client.get("/api/workflows/definitions/").json()["workflows"]
        self.assertEqual((len(found), {f["name"] for f in found} & {"not yours"}), (22, set()))
        self.assertEqual([v["number"] for v in found[0]["versions"]], [3, 2, 1])
