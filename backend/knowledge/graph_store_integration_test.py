"""Persistent graph behaviour on real PostgreSQL."""
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from . import graph_store, ml_search
from .models import KnowledgeChunk, KnowledgeDocument, KnowledgeGraphIndex, KnowledgeMention
from .retrieval import RetrievalError

QUESTION = "Where is the maker of the Project Cedar coolant pump?"


class GraphStoreTests(TestCase):
    def setUp(self):
        ml_search.reset()
        for target in ("knowledge.hybrid.config", "knowledge.ml_search.config", "knowledge.graph_store.config"):
            p = patch(target, return_value=("ollama", "test")); p.start(); self.addCleanup(p.stop)
        p = patch("knowledge.ml_search.embed", side_effect=lambda t: [[1., 0., 0.]]*len(t))
        self.embed = p.start(); self.addCleanup(p.stop)
        self.cedar = self.chunk("a", "The Project Cedar coolant pump is model SKU-42.")
        self.maker = self.chunk("a", "SKU-42 is built by Tanaka Industrial.")
        self.city = self.chunk("a", "Tanaka Industrial operates from Osaka.")
        self.noise = self.chunk("a", "Delivery takes five days.")
        self.other = self.chunk("b", "SKU-42 PRIVATE-7 belongs to Tanaka Industrial.")

    def chunk(self, owner, text, metadata=None):
        doc = KnowledgeDocument.objects.create(owner_sub=owner, filename=text[:12], byte_size=1, status="ready",
                                               embedding_provider="ollama", embedding_model="test")
        return KnowledgeChunk.objects.create(document=doc, index=0, text=text, embedding=[0., 1., 0.],
                                             chunk_metadata=metadata or {})

    def ids(self, result):
        return [e["chunk_id"] for e in result["evidence"]]

    def test_two_hops_reach_evidence_that_search_cannot(self):
        self.assertNotIn(self.city.pk, [r["chunk_id"] for r in ml_search.search(QUESTION, "a")["evidence"]])
        result = graph_store.retrieve(QUESTION, "a", max_hops=2)
        self.assertEqual(self.ids(result)[:1], [self.cedar.pk])
        self.assertIn(self.city.pk, self.ids(result))
        self.assertNotIn(self.noise.pk, self.ids(result))
        city = next(e for e in result["evidence"] if e["chunk_id"] == self.city.pk)
        self.assertEqual(city["hop"], 2)
        self.assertEqual([(s["chunk_id"], s["entity"]) for s in city["path"]],
                         [(self.cedar.pk, "SKU-42"), (self.maker.pk, "Tanaka Industrial")])

    def test_hop_limit(self):
        self.assertNotIn(self.city.pk, self.ids(graph_store.retrieve(QUESTION, "a", max_hops=1)))

    def test_never_crosses_owner_or_selected_documents(self):
        self.assertNotIn(self.other.pk, self.ids(graph_store.retrieve(QUESTION, "a", max_hops=3)))
        scope = [self.cedar.document_id, self.city.document_id]
        self.assertEqual(self.ids(graph_store.retrieve(QUESTION, "a", document_ids=scope)), [self.cedar.pk])
        with self.assertRaises(RetrievalError):
            graph_store.retrieve(QUESTION, "a", document_ids=[self.other.document_id])

    def test_only_scoped_documents_are_indexed(self):
        graph_store.retrieve(QUESTION, "a", document_ids=[self.cedar.document_id])
        self.assertEqual(list(KnowledgeGraphIndex.objects.values_list("document_id", flat=True)),
                         [self.cedar.document_id])

    def test_metadata_filter_applies_to_expanded_evidence(self):
        for chunk, sheet in ((self.cedar, "In"), (self.maker, "Out")):
            chunk.chunk_metadata = {"source": {"worksheet": sheet}}; chunk.save()
        result = graph_store.retrieve(QUESTION, "a", metadata_filters={"worksheet": "In"})
        self.assertEqual(self.ids(result), [self.cedar.pk])

    def test_indexing_is_idempotent(self):
        self.assertEqual(graph_store.ensure_index("a"), 4)
        count = KnowledgeMention.objects.count()
        self.assertEqual(graph_store.ensure_index("a"), 0)
        self.assertEqual(KnowledgeMention.objects.count(), count)

    def test_new_extractor_version_reindexes(self):
        graph_store.ensure_index("a")
        with patch.object(graph_store, "VERSION", graph_store.VERSION + 1):
            self.assertEqual(graph_store.ensure_index("a"), 4)

    def test_deleting_a_document_removes_its_graph_data(self):
        graph_store.ensure_index("a")
        self.maker.document.delete()
        self.assertFalse(KnowledgeMention.objects.filter(document_id=self.maker.document_id).exists())
        self.assertNotIn(self.city.pk, self.ids(graph_store.retrieve(QUESTION, "a")))

    def test_entity_found_in_most_documents_is_ignored(self):
        extra = [self.chunk("a", f"SKU-42 stock note {i}.") for i in range(6)]
        result = graph_store.retrieve(QUESTION, "a")
        self.assertEqual([e for e in result["links"] if "SKU-42" in e["entities"]], [])
        self.assertTrue(extra)

    def test_too_many_unindexed_documents_is_explicit(self):
        with patch.object(graph_store, "MAX_INDEX_ON_READ", 1):  # bounded work per question, never a refusal
            waiting = graph_store._pending("a", None).count()
            self.assertGreater(waiting, 1)
            for left in range(waiting - 1, -1, -1):
                self.assertTrue(graph_store.retrieve(QUESTION, "a")["evidence"])
                self.assertEqual(graph_store._pending("a", None).count(), left)

    def test_clauses_share_one_embedding_call(self):
        graph_store.retrieve("Who makes the pump? What does delivery take?", "a")
        self.assertEqual(self.embed.call_count, 1)

    def test_invalid_hops(self):
        for hops in (0, 4, True):
            with self.assertRaises(ValueError):
                graph_store.retrieve(QUESTION, "a", max_hops=hops)

    def test_command(self):
        out = StringIO()
        call_command("index_graph", owner="a", stdout=out)
        self.assertIn("4", out.getvalue())
