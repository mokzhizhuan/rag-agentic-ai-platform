"""Real PostgreSQL coverage for scope, caching and lexical retrieval."""
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from . import ml_search, neural_rerank
from .models import KnowledgeChunk, KnowledgeDocument
from .retrieval import RetrievalError


class MlSearchTests(TestCase):
    def setUp(self):
        ml_search.reset()
        for target in ("knowledge.hybrid.config", "knowledge.ml_search.config"):
            p = patch(target, return_value=("ollama", "test")); p.start(); self.addCleanup(p.stop)
        p = patch("knowledge.ml_search.embed", side_effect=lambda t: [[1., 0., 0.]]*len(t))
        self.embed = p.start(); self.addCleanup(p.stop)
        self.pump = self.chunk("a", "pump.txt", "The coolant pump reports weekly.", [1., .1, 0.])
        self.zh = self.chunk("a", "zh.txt", "温度传感器安装在主泵旁边。", [0., 1., 0.])
        self.other = self.chunk("b", "b.txt", "The coolant pump PRIVATE-B.", [1., 0., 0.])

    def chunk(self, owner, name, text, vector, model="test"):
        doc = KnowledgeDocument.objects.create(owner_sub=owner, filename=name, byte_size=1, status="ready",
                                               embedding_provider="ollama", embedding_model=model)
        return KnowledgeChunk.objects.create(document=doc, index=0, text=text, embedding=vector)

    def test_never_returns_another_owner(self):
        for ids in (None, [self.pump.document_id]):
            rows = ml_search.search("coolant pump", "a", document_ids=ids)["evidence"]
            self.assertEqual([r["chunk_id"] for r in rows if "pump" in r["text"]], [self.pump.pk])
        with self.assertRaises(RetrievalError):
            ml_search.search("coolant pump", "a", document_ids=[self.other.document_id])

    def test_cjk_found_lexically_when_embedding_misses(self):
        rows = ml_search.search("温度传感器安装在哪里", "a")["evidence"]
        self.assertEqual(rows[0]["chunk_id"], self.zh.pk)

    def test_repeated_question_is_embedded_once(self):
        ml_search.search("coolant pump", "a"); ml_search.search("coolant pump", "a")
        self.assertEqual(self.embed.call_count, 1)

    def test_new_and_deleted_documents_are_seen_immediately(self):
        ml_search.search("valve", "a")
        new = self.chunk("a", "valve.txt", "The valve is blue.", [0., 0., 1.])
        self.assertEqual(ml_search.search("valve", "a")["evidence"][0]["chunk_id"], new.pk)
        new.document.delete()
        self.assertNotIn("valve", str(ml_search.search("valve", "a")["evidence"]))

    def test_large_corpus_falls_back_to_postgres(self):
        with patch.object(ml_search, "MAX_CHUNKS", 1):
            result = ml_search.search("coolant pump", "a")
        self.assertEqual(result["lexical"], "postgres")
        self.assertEqual(result["evidence"][0]["chunk_id"], self.pump.pk)

    def test_reports_stages_and_confidence(self):
        result = ml_search.search("coolant pump reports", "a")
        self.assertEqual(set(result["timings"]), {"embedding", "lexical", "database", "rerank", "total"})
        self.assertEqual(result["confidence"], result["evidence"][0]["relevance"])
        self.assertEqual(result["reranker"], "neural")

    def test_no_documents(self):
        result = ml_search.search("coolant pump", "nobody")
        self.assertEqual((result["evidence"], result["confidence"]), ([], 0.0))
        self.embed.assert_not_called()

    def test_prime_embeds_all_clauses_in_one_call(self):
        ml_search.prime(["coolant pump", "valve"], "a")
        ml_search.search("coolant pump", "a"); ml_search.search("valve", "a")
        self.assertEqual(self.embed.call_count, 1)

    def test_invalid_top_k(self):
        for k in (0, 21, True):
            with self.assertRaises(ValueError):
                ml_search.search("coolant pump", "a", top_k=k)


class SiblingCodeTests(SimpleTestCase):
    def order(self, question, *texts):
        rows = [dict(chunk_id=n, text=t, similarity=.5, rrf_score=.03, keyword_score=0) for n, t in enumerate(texts, 1)]
        return [r["text"] for r in neural_rerank.rerank(question, rows, neural_rerank.default_model())]

    def test_exact_code_beats_a_sibling_in_the_question_language(self):
        wanted, sibling = "水泵HP-310的价格是1,360新元。", "The price of the pump HP-201 is SGD 2113."
        self.assertEqual(self.order("What is the price of the pump HP-310?", sibling, wanted)[0], wanted)

    def test_other_code_families_and_plain_text_keep_their_rank(self):
        question, seal = "What does the pump HP-310 seal cost?", "The pump seal S-12 costs SGD 5; the pump seal cost includes tax."
        warranty = "The pump warranty is 24 months."
        rows = [dict(chunk_id=n, text=t, similarity=.5, rrf_score=.03, keyword_score=0) for n, t in enumerate((seal, warranty), 1)]
        model = neural_rerank.default_model()
        expected = model.predict(neural_rerank.features(question, rows)).tolist()
        found = {r["chunk_id"]: r["relevance"] for r in neural_rerank.rerank(question, rows, model)}
        self.assertEqual([found[1], found[2]], expected)
