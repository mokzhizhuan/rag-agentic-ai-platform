import unittest
from importlib.util import find_spec
from unittest.mock import patch
from . import research_agent as agent


class AgentTests(unittest.TestCase):
    def setUp(self):
        for name in ("search", "retrieve_graph", "_context", "_save"):
            mock = patch.object(agent, name)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)
        self.search.return_value = {"advanced": [dict(chunk_id=4, document_id=1, text="private")]}
        self.retrieve_graph.return_value = {"evidence": []}
        self._context.return_value = {"notes": ["secret"]}
        self._save.return_value = 9

    def execute(self, question="hello", **kwargs):
        return agent.run(question, "user", document_ids=[1], engine="local", **kwargs)

    def test_default(self):
        result = self.execute()
        self.assertEqual(result["status"], "complete")
        self.assertNotIn("private", str(result["trace"]))
        self._save.assert_not_called()
        self._context.assert_not_called()

    def test_fallback(self):
        result = self.execute("first? second?", metadata_filters={"tag": "x"})
        self.assertEqual(result["plan"], ["graph", "review", "fallback"])
        for call in (self.search, self.retrieve_graph):
            self.assertEqual(call.call_args.args[1], "user")
            self.assertEqual(call.call_args.kwargs["document_ids"], [1])
            self.assertEqual(call.call_args.kwargs["metadata_filters"], {"tag": "x"})

    def test_memory(self):
        result = self.execute(conversation_id=3, recall=True, save_note=" explicit ")
        self._context.assert_called_once_with("user", 3, True)
        self._save.assert_called_once_with("user", "explicit")
        self.assertEqual(result["saved_id"], 9)
        self.assertNotIn("secret", str(self.search.call_args))

    def test_no_evidence(self):
        self.search.return_value = {"advanced": []}
        self.assertEqual(self.execute()["status"], "no_evidence")

    def test_cancel(self):
        result = self.execute(cancelled=lambda: self.search.called, save_note="skip")
        self.assertEqual(result["status"], "cancelled")
        self._save.assert_not_called()

    def test_timeout(self):
        with patch.object(agent, "monotonic", side_effect=[0, 2]):
            self.assertEqual(self.execute(timeout=1)["status"], "timeout")
        self.search.assert_not_called()

    def test_limit(self):
        self.assertEqual(self.execute(max_steps=1, save_note="skip")["status"], "step_limit")
        self._save.assert_not_called()

    def test_invalid(self):
        for ids in ([], None, [True], [1, 1]):
            with self.assertRaises(ValueError):
                agent.run("hello", "u", document_ids=ids)
        for opts in (dict(save_note=" "), dict(recall="yes"), dict(timeout=float("nan"))):
            with self.assertRaises(ValueError):
                self.execute(**opts)

    def test_denied(self):
        self._context.side_effect = ValueError("Unavailable")
        with self.assertRaises(ValueError):
            self.execute(conversation_id=5, save_note="skip")
        self._save.assert_not_called()
        self.search.assert_not_called()

    @unittest.skipUnless(find_spec("langgraph"), "LangGraph unavailable")
    def test_langgraph(self):
        result = agent.run("one? two?", "user", document_ids=[1], recall=True, save_note="note")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(result["trace"]), 5)
        self._save.assert_called_once()
