"""Statement checks, and what a saved answer shows after its documents change. On real PostgreSQL."""
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIClient

from chat.durable_models import AgentRun
from chat.memory import conversation_context
from chat.models import ChatMessage, Conversation, ConversationSummary
from core.authentication import TokenUser

from . import claim_check
from .grounding import validate_grounded_answer
from .models import KnowledgeChunk, KnowledgeDocument

SECRET = "The pump runs at 45 bar."


class ClaimTests(TestCase):
    def test_what_a_similar_sentence_may_not_change(self):
        source = "Pump PX-12 by Marta Keller runs at 45 bar for 3 hours and costs EUR 20. It does not need oil."
        plain = "Pump PX-12 by Marta Keller runs at 45 bar for 3 hours and costs EUR 20."
        for claim, reason in (("Pump PX-12 runs at 45 bar.", ""), ("Pump PX-12 runs at 54 bar.", "number"), ("Pump PX-21 runs at 45 bar.", "identity"),
                              ("Pump PX-12 runs for 3 days.", "unit"), ("Pump PX-12 costs USD 20.", "unit"), ("Pump PX-12 was built by Paula Keller.", "identity"),
                              ("Pump PX-12 does not run at 45 bar.", "negation")):
            self.assertEqual(claim_check.problem(claim, plain), reason, claim)
        self.assertEqual(claim_check.problem("泵PX-12的压力是54巴。", "泵PX-12的压力是45巴。"), "number")
        self.assertEqual(claim_check.problem("PX-12は使えます。", "PX-12は使えません。"), "negation")
        self.assertEqual(claim_check.problem("PX-12는 3일 동안 작동합니다.", "PX-12는 3시간 동안 작동합니다."), "unit")
        self.assertEqual(claim_check.problem("It does not need oil.", source), "")

    def test_every_statement_and_every_step_needs_its_citation(self):
        registry = [dict(citation_id=1, chunk_id=11, excerpts=["Line A uses pump PX-12."]), dict(citation_id=2, chunk_id=22, excerpts=["Pump PX-12 runs at 45 bar."])]
        evidence = {11: {}, 22: dict(path=[dict(chunk_id=11, entity="PX-12")])}
        review = lambda text: claim_check.review(validate_grounded_answer(text, registry)["claims"], registry, evidence)
        self.assertTrue(all(c["supported"] for c in review("Line A uses pump PX-12. [1]\nPump PX-12 runs at 45 bar. [2]")))
        self.assertEqual([c.get("reason") for c in review("Pump PX-12 runs at 45 bar. [2]")], ["step"])           # The first step is not shown.
        self.assertEqual([c.get("reason") for c in review("Line A uses pump PX-12. [9]")], ["citation"])          # An invented source.
        self.assertEqual([c.get("reason") for c in review("Line A uses pump PX-12.")], ["citation"])
        self.assertEqual(claim_check.summary(review("Line A uses pump PX-12. [1]\nThe pump is red. [9]"))["coverage"], .5)


class ReopenTests(TestCase):
    def setUp(self):
        self.user = TokenUser({"sub": "a", "realm_access": {"roles": ["rag-user"]}})
        self.client = APIClient(); self.client.force_authenticate(self.user)
        self.doc = KnowledgeDocument.objects.create(owner_sub="a", filename="pump.txt", byte_size=1, status="ready", embedding_provider="ollama", embedding_model="test")
        self.chunk = KnowledgeChunk.objects.create(document=self.doc, index=0, text=SECRET, embedding=[1.0] + [0.0] * 767)
        source = dict(document_id=self.doc.pk, chunk_id=self.chunk.pk, chunk_index=0, page=None, filename="pump.txt", citation_id=1, excerpt=SECRET)
        self.chat = Conversation.objects.create(owner_sub="a", title="t")
        ChatMessage.objects.create(conversation=self.chat, role="user", content="How much pressure?")
        self.copied = ChatMessage.objects.create(conversation=self.chat, role="assistant", content=SECRET + " [1]", sources=[dict(source, retrieval_profile="research")])
        self.written = ChatMessage.objects.create(conversation=self.chat, role="assistant", content="About forty-five.", sources=[source])
        self.run_ = AgentRun.objects.create(owner_sub="a", request_id=uuid4(), objective="How much pressure?", mode="research", status="completed", answer=SECRET + " [1]",
                                            sources=[{k: v for k, v in source.items() if k != "excerpt"}])

    def opened(self):
        messages = self.client.get(f"/api/chat/conversations/{self.chat.pk}/").json()["messages"][1:]
        return messages, self.client.get(f"/api/chat/agent-runs/{self.run_.pk}/").json()

    def test_nothing_changes_while_the_document_is_there(self):
        messages, run = self.opened()
        self.assertEqual([m["content"] for m in messages], [SECRET + " [1]", "About forty-five."])
        self.assertEqual((run["answer"], messages[0]["sources"][0]["excerpt"]), (SECRET + " [1]", SECRET))

    def test_a_removed_document_takes_its_words_with_it(self):
        self.doc.delete()
        messages, run = self.opened()
        self.assertNotIn("45 bar", str((messages, run)))
        self.assertEqual(messages[1]["content"], "About forty-five.")
        self.assertEqual({s["availability"] for m in messages for s in m["sources"]}, {"removed"})
        self.assertEqual(ChatMessage.objects.get(pk=self.copied.pk).content, SECRET + " [1]")  # Saved rows stay as they are.

    def test_a_document_that_now_belongs_to_someone_else(self):
        KnowledgeDocument.objects.update(owner_sub="b")
        self.assertNotIn("45 bar", str(self.opened()))

    def test_a_replaced_passage_is_marked(self):
        self.chunk.delete()
        messages, _ = self.opened()
        self.assertEqual((messages[0]["content"], messages[0]["sources"][0]["availability"]), (SECRET + " [1]", "changed"))

    def test_without_the_right_to_read_documents(self):
        from unittest.mock import patch
        with patch("knowledge.answer_access.may_read_documents", return_value=False):
            messages, run = self.opened()
        self.assertNotIn("45 bar", str((messages, run)))
        self.assertNotIn("forty-five", str(messages))

    def test_a_later_question_does_not_bring_it_back(self):
        ConversationSummary.objects.create(conversation=self.chat, content="assistant: " + SECRET)
        self.assertIn("45 bar", str(conversation_context(self.chat)[1]))
        self.doc.delete()
        recent, summary = conversation_context(self.chat)
        self.assertNotIn("45 bar", summary + "".join(m.content for m in recent))
