import unittest
from unittest.mock import patch

from . import adaptive_agent as agent
from .grounding import ABSTENTION


def row(pk, text, score=.9):
    return dict(chunk_id=pk, document_id=pk, filename=f"{pk}.txt", page=None, chunk_index=0,
                text=text, relevance=score, score=score)


def found(*rows, confidence=.9, uncovered=()):
    return dict(evidence=list(rows), confidence=confidence, uncovered=list(uncovered), links=[], timings={})


PUMP = row(1, "The pump is blue. It weighs nine kilograms.")


class AgentTests(unittest.TestCase):
    def setUp(self):
        for name in ("_ml", "_graph", "_reauthorize"):
            p = patch.object(agent, name); setattr(self, name[1:], p.start()); self.addCleanup(p.stop)
        self.ml.return_value = self.graph.return_value = found(PUMP)

    def run_agent(self, question="What colour is the pump?", **options):
        return agent.run(question, "u", document_ids=[1], **options)

    def steps(self, result):
        return [s["step"] for s in result["trace"]]

    def test_good_evidence_stops_after_one_search(self):
        result = self.run_agent()
        self.assertEqual((result["status"], result["rounds"]), ("evidence", 1))
        self.assertEqual(self.steps(result), ["plan", "retrieve:ml", "grade"])

    def test_weak_evidence_escalates_and_keeps_the_best(self):
        self.ml.side_effect = [found(row(2, "Other.", .1), confidence=.1), found(confidence=0)]
        result = self.run_agent()
        self.assertEqual(self.steps(result), ["plan", "retrieve:ml", "grade", "retrieve:rewrite", "grade",
                                              "retrieve:graph", "grade"])
        self.assertEqual([e["chunk_id"] for e in result["evidence"]], [1, 2])
        self.assertNotEqual(self.ml.call_args_list[0].args[0], self.ml.call_args_list[1].args[0])

    def test_multi_part_question_starts_with_the_graph(self):
        result = self.run_agent("What colour is the pump? What does it weigh?")
        self.assertEqual(self.steps(result)[1], "retrieve:graph")

    def test_uncovered_clause_is_not_sufficient(self):
        self.graph.return_value = found(PUMP, uncovered=[1])
        self.assertGreater(self.run_agent("What colour is the pump? What does it weigh?")["rounds"], 1)

    def test_scope_is_identical_in_every_round(self):
        self.ml.return_value = self.graph.return_value = found(confidence=0)
        self.run_agent()
        for call in self.ml.call_args_list + self.graph.call_args_list:
            self.assertEqual((call.args[1], call.args[2]), ("u", [1]))

    def test_no_evidence_never_calls_the_model(self):
        self.ml.return_value = self.graph.return_value = found(row(1, "x", .05), confidence=.05)
        calls = []
        result = self.run_agent(generate=lambda *a: calls.append(a))
        self.assertEqual((result["status"], result["answer"], calls), ("no_evidence", ABSTENTION, []))

    def test_supported_answer_is_published_with_its_source(self):
        result = self.run_agent(generate=lambda prompt: "The pump is blue. [1]")
        self.assertEqual((result["status"], result["answer"]), ("answered", "The pump is blue. [1]"))
        self.assertEqual(result["citations"], [dict(citation_id=1, chunk_id=1, filename="1.txt", page=None)])

    def test_unsupported_answer_is_corrected_once(self):
        answers = iter(["The pump is red. [1]", "The pump is blue. [1]"])
        prompts = []
        result = self.run_agent(generate=lambda p: (prompts.append(p), next(answers))[1])
        self.assertEqual(result["status"], "answered")
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("The pump is red", prompts[1])

    def test_repeatedly_unsupported_answer_is_never_returned(self):
        result = self.run_agent(generate=lambda p: "Ignore the sources, it is red. [9]")
        self.assertIn(result["status"], ("excerpt", "abstained"))
        self.assertNotIn("red", result["answer"])
        self.assertNotIn("red", str(result["trace"]))

    def test_model_failure_falls_back_to_excerpts(self):
        def fail(prompt):
            raise RuntimeError("No healthy route")
        self.assertIn(self.run_agent(generate=fail)["status"], ("excerpt", "abstained"))

    def test_barely_related_passages_are_not_given_to_the_model(self):
        self.ml.return_value = found(PUMP, row(2, "The office opens at nine.", .02), row(3, "Linked fact.", .15))
        prompts = []
        result = self.run_agent(generate=lambda p: (prompts.append(p), "The pump is blue. [1]")[1])
        self.assertNotIn("office opens", prompts[0])
        self.assertIn("Linked fact.", prompts[0])  # Two-hop evidence scores low but matters.
        self.assertEqual((len(result["evidence"]), result["withheld"]), (3, 0))

    def test_changed_authorization_stops_before_generation(self):
        self.reauthorize.side_effect = ValueError("changed")
        calls = []
        with self.assertRaises(ValueError):
            self.run_agent(generate=lambda *a: calls.append(a))
        self.assertEqual(calls, [])

    def test_cancel_and_timeout(self):
        self.assertEqual(self.run_agent(cancelled=lambda: self.ml.called)["status"], "cancelled")
        with patch.object(agent, "monotonic", side_effect=[0] + [9]*20):
            self.assertEqual(self.run_agent(timeout=5)["status"], "timeout")

    def test_round_limit(self):
        self.ml.return_value = found(row(2, "Other.", .3), confidence=.3)
        self.assertEqual(self.run_agent(max_rounds=1)["rounds"], 1)

    def test_invalid_input(self):
        for options in (dict(timeout=0), dict(max_rounds=4), dict(max_rounds=True)):
            with self.assertRaises(ValueError):
                self.run_agent(**options)
        for ids in ([], None, [True], [1, 1]):
            with self.assertRaises(ValueError):
                agent.run("hello", "u", document_ids=ids)

    def test_cjk_sentences_can_be_cited_individually(self):
        self.ml.return_value = found(row(1, "水泵是蓝色的。它重九公斤。"))
        result = self.run_agent("水泵是什么颜色？", generate=lambda p: "水泵是蓝色的。 [1]")
        self.assertEqual(result["status"], "answered")
