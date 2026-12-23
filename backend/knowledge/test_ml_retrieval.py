import unittest
from unittest.mock import patch

import numpy as np

from . import bm25, embedding_cache, neural_rerank, query_profile, rerank_benchmark
from .multilingual_cases import CASES, LANGUAGES, PASSAGES, corpus


class CorpusTests(unittest.TestCase):
    def test_every_answer_is_visible_to_its_case(self):
        for case in CASES:
            if case.gold:
                self.assertIn(case.gold, dict(corpus(case.corpus)))

    def test_languages_are_balanced(self):
        counts = {lang: sum(p[0] == lang for p in PASSAGES.values()) for lang in LANGUAGES}
        self.assertEqual(len(set(counts.values())), 1)


class Bm25Tests(unittest.TestCase):
    def test_rare_term_outranks_common_term(self):
        index = bm25.Index([(1, "pump pump report"), (2, "pump SKU-42"), (3, "pump valve")])
        self.assertEqual(index.search("pump SKU-42", 3)[0][0], 2)

    def test_cjk_matches_without_spaces(self):
        index = bm25.Index(corpus("zh"))
        self.assertEqual(index.search("温度传感器安装在哪里？", 1)[0][0], "sensor-b-zh")

    def test_no_shared_terms_returns_nothing(self):
        self.assertEqual(bm25.Index([(1, "pump")]).search("invoice", 5), [])

    def test_question_words_do_not_match_passages(self):
        self.assertEqual(bm25.Index([(1, "It is what it is")]).search("What is the pump?", 5), [])

    def test_empty_corpus(self):
        self.assertEqual(bm25.Index([]).search("pump", 5), [])

    def test_equal_scores_are_ordered_by_identity(self):
        index = bm25.Index([(9, "pump"), (3, "pump")])
        self.assertEqual([pk for pk, _ in index.search("pump", 2)], [3, 9])


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.calls = []
        self.cache = embedding_cache.VectorCache(size=2, ttl=10, clock=lambda: self.now)

    def embed(self, texts):
        self.calls.append(list(texts))
        return [[float(len(t)), 1.0] for t in texts]

    def get(self, texts, owner="u", model="m"):
        return self.cache.get_many(owner, "ollama", model, texts, self.embed)

    def test_only_missing_texts_are_embedded_in_one_call(self):
        self.get(["aa"])
        self.assertEqual(self.get(["aa", "bbb"]), [[2.0, 1.0], [3.0, 1.0]])
        self.assertEqual(self.calls, [["aa"], ["bbb"]])

    def test_owner_and_model_do_not_share_entries(self):
        self.get(["aa"]); self.get(["aa"], owner="v"); self.get(["aa"], model="n")
        self.assertEqual(len(self.calls), 3)

    def test_expired_entry_is_embedded_again(self):
        self.get(["aa"]); self.now = 11; self.get(["aa"])
        self.assertEqual(len(self.calls), 2)

    def test_least_recent_entry_is_evicted(self):
        for text in ("aa", "bb", "aa", "cc", "aa", "bb"):
            self.get([text])
        self.assertEqual(self.calls, [["aa"], ["bb"], ["cc"], ["bb"]])

    def test_question_text_is_not_retained(self):
        self.get(["confidential question"])
        self.assertNotIn("confidential", repr(vars(self.cache)))

    def test_caller_cannot_mutate_cached_vector(self):
        self.get(["aa"])[0][0] = 99
        self.assertEqual(self.get(["aa"])[0], [2.0, 1.0])

    def test_repeated_text_in_one_batch(self):
        self.assertEqual(len(self.get(["aa", "aa"])), 2)
        self.assertEqual(self.calls, [["aa"]])


class ProfileTests(unittest.TestCase):
    def test_language(self):
        for text, lang in (("How long is it?", "en"), ("退货期限是多少天", "zh"),
                           ("返品期限は何日ですか", "ja"), ("반품 기한은", "ko")):
            self.assertEqual(query_profile.profile(text)["language"], lang)

    def test_kind(self):
        for text, kind in (("What is SKU-42?", "lookup"),
                           ("When is delivery? What is the price?", "multi"),
                           ("Compare the pump and the valve", "compare"),
                           ("比较水泵和阀门", "compare"),
                           ("Give an overview of all policies", "broad")):
            self.assertEqual(query_profile.profile(text)["kind"], kind)


def row(pk, text, similarity=None, rrf=.02, lexical=None):
    return dict(chunk_id=pk, text=text, similarity=similarity, rrf_score=rrf, keyword_score=lexical)


class NeuralTests(unittest.TestCase):
    def test_features_are_bounded_and_finite(self):
        rows = [row(1, "pump report", .9, .03, 4.), row(2, "valve", None, .01, None), row(3, "")]
        x = neural_rerank.features("pump report?", rows)
        self.assertEqual(x.shape, (3, len(neural_rerank.FEATURES)))
        self.assertTrue(np.isfinite(x).all() and (x >= 0).all() and (x <= 1).all())

    def test_training_learns_a_nonlinear_rule(self):
        rng = np.random.default_rng(1)
        x = rng.random((400, len(neural_rerank.FEATURES)))
        y = ((x[:, 0] > .5) != (x[:, 1] > .5)).astype(float)
        model = neural_rerank.train(x[:300], y[:300], epochs=1500, seed=1)
        accuracy = ((model.predict(x[300:]) > .5) == y[300:]).mean()
        self.assertGreater(accuracy, .85)

    def test_saved_model_predicts_identically(self):
        x = np.random.default_rng(2).random((20, len(neural_rerank.FEATURES)))
        model = neural_rerank.train(x, (x[:, 0] > .5).astype(float), epochs=20)
        again = neural_rerank.Network.from_dict(model.to_dict())
        np.testing.assert_allclose(model.predict(x), again.predict(x), atol=1e-6)

    def test_weights_for_other_features_are_rejected(self):
        x = np.random.default_rng(2).random((20, len(neural_rerank.FEATURES)))
        data = neural_rerank.train(x, (x[:, 0] > .5).astype(float), epochs=1).to_dict()
        with self.assertRaises(ValueError):
            neural_rerank.Network.from_dict(dict(data, features=["other"]))

    def test_rerank_adds_probability_and_keeps_evidence(self):
        rows = [row(1, "The valve is red.", .3), row(2, "The pump report is weekly.", .8, .03, 3.)]
        ranked = neural_rerank.rerank("When is the pump report?", rows, neural_rerank.default_model())
        self.assertEqual(ranked[0]["chunk_id"], 2)
        self.assertEqual(ranked[0]["text"], rows[1]["text"])
        self.assertTrue(0 <= ranked[1]["relevance"] <= ranked[0]["relevance"] <= 1)

    def test_rerank_empty(self):
        self.assertEqual(neural_rerank.rerank("pump?", [], neural_rerank.default_model()), [])


class CrossEncoderTests(unittest.TestCase):
    class Encoding:
        def __init__(self, n):
            self.ids, self.attention_mask, self.type_ids = [1]*n, [1]*n, [0]*n

    def make(self, logits):
        outer = self
        class Tokenizer:
            def encode_batch(self, pairs):
                return [outer.Encoding(len(text)) for _, text in pairs]
        class Session:
            def run(self, names, feed):
                outer.feeds.append(feed)
                return [np.array(logits(len(feed["input_ids"])))]
        self.feeds = []
        return neural_rerank.CrossEncoder(Session(), Tokenizer(), ("input_ids", "attention_mask"))

    def test_batches_are_padded_and_bounded(self):
        model = self.make(lambda n: [[0.]]*n)
        scores = model.score("q", ["a"*(i+1) for i in range(10)])
        self.assertEqual([f["input_ids"].shape for f in self.feeds], [(8, 8), (2, 10)])
        self.assertEqual(set(self.feeds[0]), {"input_ids", "attention_mask"})
        self.assertEqual(self.feeds[0]["attention_mask"][0].sum(), 1)
        self.assertEqual(scores, [.5]*10)

    def test_two_class_output(self):
        self.assertGreater(self.make(lambda n: [[-2., 2.]]*n).score("q", ["a"])[0], .95)

    def test_non_finite_score_is_rejected(self):
        with self.assertRaises(ValueError):
            self.make(lambda n: [[float("nan")]]*n).score("q", ["a"])

    def test_not_configured(self):
        with patch.dict("os.environ", RAG_CROSS_ENCODER_DIR=""):
            self.assertIsNone(neural_rerank.cross_encoder())


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = rerank_benchmark.evaluate(rerank_benchmark.offline_similarity)

    def test_topics_used_for_testing_are_never_used_for_training(self):
        seen = set()
        for train, test in rerank_benchmark.folds():
            self.assertFalse({c.topic for c in train if c.topic} & {c.topic for c in test if c.topic})
            self.assertFalse({c.question for c in train} & {c.question for c in test})
            seen.update(test)
        self.assertEqual(seen, set(CASES))

    def test_every_case_is_scored_once_per_method(self):
        self.assertEqual(len(self.data["details"]), len(CASES))
        for item in self.data["details"]:
            self.assertEqual(set(item["ranked"]), set(rerank_benchmark.METHODS))

    def test_neural_does_not_regress_from_fusion(self):
        same = rerank_benchmark.summary([r for r in self.data["details"] if r["language"] == r["corpus"]])
        self.assertGreaterEqual(same["neural"]["recall_at_1"], same["fused"]["recall_at_1"])

    def test_offline_proxy_has_no_cross_language_signal(self):
        cross = rerank_benchmark.summary([r for r in self.data["details"] if r["language"] != r["corpus"]])
        self.assertEqual(cross["neural"]["recall_at_1"], 0)

    def test_either_signal_alone_is_enough_to_rank(self):
        model = neural_rerank.default_model()
        rows = [row(1, "Unrelated words entirely.", .9, .0164), row(2, "The pump report is weekly.", None, .0164, 3.)]
        self.assertEqual(neural_rerank.rerank("When is the pump report?", rows, model)[0]["chunk_id"], 2)
        rows = [row(1, "水泵每周报告。", .9, .0164), row(2, "访客佩戴徽章。", .5, .0161)]
        ranked = neural_rerank.rerank("When is the pump report?", rows, model)
        self.assertEqual(ranked[0]["chunk_id"], 1)
        self.assertGreater(ranked[0]["relevance"], 2 * ranked[1]["relevance"])

    def test_shipped_weights_declare_their_origin(self):
        self.assertEqual(neural_rerank.default_model().source, "offline-proxy")
