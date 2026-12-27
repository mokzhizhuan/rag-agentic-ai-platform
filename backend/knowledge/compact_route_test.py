"""RAG_RESEARCH_COMPACT=1: the route with one embedding model, for servers where the chat model has to stay loaded. On real PostgreSQL with fake models."""
import json
import threading
import time
from contextlib import contextmanager
from unittest.mock import patch

from django.test import SimpleTestCase, TransactionTestCase

from core import ai_resources

from . import answer_planner, embeddings, evidence_reader, evidence_routing, model_router
from . import evidence_routing_test as routed
from .embedding_cache import VectorCache

row = lambda n, text: dict(chunk_id=n, text=text, filename="f", document_id=n, page=None, chunk_index=0, score=1)


class CompactTests(SimpleTestCase):
    def test_off_by_default_and_apart_from_the_other_route(self):
        with patch.dict("os.environ", {"RAG_RESEARCH_COMPACT": "0", "RAG_RESEARCH_ROUTING": "0"}):
            self.assertFalse(evidence_routing.enabled()); self.assertEqual(embeddings.mapped(), {})
        with patch.dict("os.environ", {"RAG_RESEARCH_COMPACT": "0", "RAG_RESEARCH_ROUTING": "1"}):
            self.assertEqual(evidence_routing.policy()["ranker_model"], "bge-m3"); self.assertEqual(embeddings.mapped(), {})
        with patch.dict("os.environ", {"RAG_RESEARCH_COMPACT": "1", "RAG_RESEARCH_ROUTING": "1"}):
            self.assertIsNone(evidence_routing.policy()["ranker_model"])
            self.assertEqual(len(evidence_routing.policy()["weights"]), 10)

    def test_a_weekday_is_a_time_and_not_a_name(self):
        need = answer_planner.everyday(answer_planner.understand("Does Hannah Cole pay for a child on a Tuesday?"))
        self.assertEqual(need.names, ["Hannah Cole"])

    def test_a_rule_for_weekdays_does_not_settle_the_weekend(self):
        for question, text, reason in (("Is it free on a Sunday?", "Children travel free on weekdays.", "other_day"), ("星期天要买票吗？", "工作日免票。", "other_day"),
                                       ("日曜日は安くなりますか？", "平日は半額です。", "other_day"), ("토요일에 깎아 주나요?", "평일에는 깎아 줍니다.", "other_day"),
                                       ("Is it free on a Tuesday?", "Children travel free on weekdays.", ""), ("Is it open on Sunday?", "It is open on weekdays and on Sunday mornings.", ""),
                                       ("周末开门吗？", "周末只在上午开门。", "")):
            self.assertEqual(answer_planner.contradicts(answer_planner.understand(question), answer_planner.statements([row(1, text)], loose=True)), reason, question)

    def test_a_title_does_not_end_a_sentence(self):
        rows = [row(1, "Night calls are answered by Dr. Imogen Slater. The lamp is green.")]
        self.assertEqual([s.text for s in answer_planner.statements(rows, titles=True)], ["Night calls are answered by Dr. Imogen Slater.", "The lamp is green."])
        self.assertEqual([s.text for s in answer_planner.statements([row(1, "He met the Dr.")], titles=True)], ["He met the Dr."])
        self.assertEqual(len(answer_planner.statements(rows)), 3)   # Unchanged for everybody else.

    def test_only_the_judge_is_read_from_its_file(self):
        sent = []

        class Reply:
            status_code = 200

            def iter_lines(self):
                yield json.dumps(dict(response="yes", done=True, logprobs=[dict(token="yes", logprob=-.1)])).encode()

        @contextmanager
        def post(url, json=None, **kwargs):
            sent.append(json["options"]); yield Reply()
        for compact, scored in (("1", True), ("0", True), ("1", False)):
            with patch.dict("os.environ", {"RAG_RESEARCH_COMPACT": compact}), patch("requests.post", post):
                model_router._stream("http://model", "m", "p", 1, model_router.Call(model_router.monotonic() + 5, lambda: False, scored))
        self.assertEqual([(o.get("use_mmap"), o.get("num_batch"), o["num_ctx"]) for o in sent], [(True, 128, 4096), (None, None, 4096), (None, None, 4096)])


class CompactAnswerTests(routed.RoutedAnswerTests):
    """Everything the other route promises holds here too."""
    def setUp(self):
        super().setUp()
        setting = patch.dict("os.environ", {"RAG_RESEARCH_COMPACT": "1", "RAG_RESEARCH_ROUTING": "0"})
        setting.start(); self.addCleanup(setting.stop)

    def test_off_by_default(self):
        with patch.dict("os.environ", {"RAG_RESEARCH_COMPACT": "0"}):
            self.assertFalse(evidence_routing.enabled() or evidence_reader.wide())

    def test_a_missing_second_embedding_model_is_an_error_and_weakens_nothing(self):
        self.add("The lantern cafe is led by chef Mira Solano.")
        self.close = lambda question, texts: self.fail("There is no second model here.")
        self.assertEqual(self.ask_all("Who runs the kitchen of the lantern cafe?", lambda prompt: .99)[0]["status"], "answered")

    def test_no_second_embedding_model_is_ever_asked(self):
        self.add("The lantern cafe is led by chef Mira Solano.")
        with patch.object(evidence_reader.Reader, "closest", side_effect=AssertionError("second model")):
            options = [dict(similarity=.7, facts=["a"]), dict(similarity=.6, facts=["b"])]
            evidence_reader.Reader("a", self.ids("a")).compare("q", options)
        self.assertEqual([o["close"] for o in options], [.7, .6])

    def test_the_first_question_names_what_does_not_count_and_the_second_is_stricter(self):
        first, second = evidence_reader.looks("How long?", answer_planner.statements([row(1, "The tour lasts 75 minutes.")]))
        self.assertIn("A different thing, person, time or condition does not.", first); self.assertIn("75 minutes", first); self.assertIn("exactly this question", second)

    def test_a_full_queue_is_an_error_and_never_a_refusal(self):
        self.add("The lantern cafe is led by chef Mira Solano.")
        with patch.object(evidence_reader, "one_turn", side_effect=ai_resources.ResourceError("busy")), self.assertRaises(evidence_reader.RetrievalError):
            self.ask_all("Who runs the kitchen of the lantern cafe?", lambda prompt: .99)


class TurnTests(TransactionTestCase):
    """Real PostgreSQL locks, as between the web and the worker processes."""
    def setUp(self):
        for p in (patch.dict("os.environ", RAG_AI_RESOURCES="1", RAG_AI_WAIT_SECONDS="0", RAG_AI_QUEUE_SECONDS="0"), patch.object(ai_resources, "_state", ai_resources.Breaker())):
            p.start(); self.addCleanup(p.stop)

    def elsewhere(self):
        """Whether somebody else gets a turn right now."""
        found = []

        def run():
            try:
                with ai_resources.local_call():
                    found.append(True)
            except ai_resources.ResourceError:
                found.append(False)
        thread = threading.Thread(target=run); thread.start(); thread.join()
        return found[0]

    def test_one_turn_covers_all_calls_of_a_question_and_nobody_else(self):
        with ai_resources.one_turn():
            for _ in range(3):
                with ai_resources.short_call():
                    self.assertFalse(self.elsewhere())
            with ai_resources.one_turn():
                pass
            self.assertFalse(self.elsewhere())          # The inner one did not end it.
        self.assertTrue(self.elsewhere())

    def test_an_error_or_a_cancellation_gives_the_turn_back(self):
        for error in (RuntimeError, GeneratorExit):
            with self.assertRaises(error), ai_resources.one_turn():
                raise error
            self.assertTrue(self.elsewhere())

    def test_everybody_is_served_in_order(self):
        served, threads = [], []

        def wait(name):
            with ai_resources.one_turn():
                served.append(name)
        with patch.dict("os.environ", RAG_AI_QUEUE_SECONDS="20"):
            with ai_resources.one_turn():
                for name in ("research", "standard", "research again"):
                    threads.append(threading.Thread(target=wait, args=(name,))); threads[-1].start(); time.sleep(.3)
                self.assertEqual(served, [])
            for thread in threads:
                thread.join()
        self.assertEqual(served, ["research", "standard", "research again"])

    def test_the_longer_queue_is_opt_in_and_bounded(self):
        self.assertEqual(ai_resources.settings()["wait"], 0)
        with patch.dict("os.environ", RAG_AI_QUEUE_SECONDS="90"):
            self.assertEqual(ai_resources.settings()["wait"], 90)
        with patch.dict("os.environ", RAG_AI_QUEUE_SECONDS="121"), self.assertRaises(ValueError):
            ai_resources.settings()

    def test_two_questions_of_one_person_never_wait_for_each_other(self):
        cache, started, seconds = VectorCache(), threading.Event(), []

        def embed(texts):
            started.set()
            with ai_resources.short_call():
                return [[1.0]] * len(texts)
        with patch.dict("os.environ", RAG_AI_QUEUE_SECONDS="60"):
            with ai_resources.one_turn():
                other = threading.Thread(target=cache.get_many, args=("a", "ollama", "m", ["same words"], embed)); other.start()
                started.wait(5)                                  # It is embedding the same words, and waits for our turn.
                began = time.monotonic()
                self.assertEqual(cache.get_many("a", "ollama", "m", ["same words"], embed), [[1.0]])
                seconds.append(time.monotonic() - began)
            other.join()
        self.assertLess(seconds[0], 5)

    def test_without_admission_control_the_turns_of_this_process_are_used(self):
        with patch.dict("os.environ", RAG_AI_RESOURCES="0"), ai_resources.one_turn(), ai_resources.short_call():
            self.assertTrue(ai_resources._short.busy)
        self.assertFalse(ai_resources._short.busy)


class NearMissTests(SimpleTestCase):
    def test_the_default_mode_never_offers_another_day_or_a_similar_name_to_the_judge(self):
        """Known failures of the shipped mode: the model said yes to these, so they must not reach it."""
        for question, text, offered in (("星期天学生也是半价吗？", "工作日学生半价。", 0), ("日曜日も学生は半額ですか？", "平日は学生が半額です。", 0), ("일요일에도 학생은 반값인가요?", "평일에는 학생이 반값입니다.", 0), ("Do students pay half on Sundays?", "On weekdays students pay half.", 0),
                                        ("紫荆厅可以坐多少人？", "紫藤厅可以坐40人。", 0), ("萩の間には何人入れますか？", "藤の間には40人が入れます。", 0), ("느티나무실에는 몇 명이 들어갈 수 있나요?", "등나무실에는 40명이 들어갈 수 있습니다.", 0),
                                        ("紫藤厅可以坐多少人？", "紫藤厅可以坐40人。", 1), ("藤の間には何人入れますか？", "藤の間には40人が入れます。", 1), ("등나무실에는 몇 명이 들어갈 수 있나요?", "등나무실에는 40명이 들어갈 수 있습니다.", 1), ("星期三学生也是半价吗？", "工作日学生半价。", 1)):
            with patch.object(evidence_reader, "apply_document_scope"):
                reader = evidence_reader.Reader("a", [1])
            reader.rows = {1: row(1, text)}
            with patch.dict("os.environ", {"RAG_RESEARCH_COMPACT": "0", "RAG_RESEARCH_ROUTING": "0"}), patch.object(reader, "exact"), patch.object(reader, "similar", lambda pairs: [.9] * len(pairs)), patch.object(reader, "related", return_value=[]):
                self.assertEqual(len(reader.candidates(question)[1]), offered, question)
