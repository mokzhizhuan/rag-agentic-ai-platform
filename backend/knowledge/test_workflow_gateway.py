import unittest
from unittest.mock import Mock, AsyncMock, patch
from . import workflow_gateway as w


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.good = Mock(return_value=("answer", 10, 2))
        self.bad = Mock(side_effect=TimeoutError)
        self.g = w.Gateway({"primary": self.bad, "secondary": self.good})

    @patch.object(w.time, "sleep")
    def test_open_and_fallback(self, sleep):
        result = self.g.generate("hello")
        self.assertEqual(result["attempts"], 3)
        self.assertEqual(result["charged"], 790)
        self.g.generate("again")
        self.assertEqual(self.bad.call_count, 2)

    def test_recovery(self):
        self.g.health["primary"] = (2, 0)
        self.bad.side_effect = None
        self.bad.return_value = ("ok", 1, 1)
        self.assertEqual(self.g.generate("hello")["route"], "primary")
        self.assertEqual(self.g.health["primary"], (0, 0))

    def test_budget(self):
        with self.assertRaises(ValueError):
            self.g.generate("hello", budget=1)
        self.bad.assert_not_called()

    def test_permanent(self):
        self.bad.side_effect = PermissionError
        with self.assertRaises(PermissionError):
            self.g.generate("hello")
        self.good.assert_not_called()

    def test_overrun(self):
        with self.assertRaises(ValueError):
            w.Gateway({"only": self.good}).generate("hello", limit=1)

    def test_empty(self):
        with self.assertRaises(RuntimeError):
            w.Gateway({}).generate("hello")


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        mock = patch.object(w, "run")
        self.run = mock.start()
        self.addCleanup(mock.stop)
        self.run.return_value = {"status": "complete", "result": {
            "evidence": [{"chunk_id": 4, "excerpt": "policy"}]}}
        self.session = AsyncMock()
        self.g = Mock()

    async def test_denied(self):
        with self.assertRaises(PermissionError):
            await w.workflow(self.g, "test", "u", [1], session=self.session)
        self.session.call_tool.assert_not_called()
        self.g.generate.assert_not_called()

    async def test_empty(self):
        self.run.return_value = {"status": "no_evidence"}
        result = await w.workflow(self.g, "test", "u", [1])
        self.assertEqual(result["status"], "no_evidence")
        self.g.generate.assert_not_called()

    async def test_tool(self):
        self.session.call_tool.return_value = Mock(isError=False, content=[Mock(type="text", text="rule")])
        self.g.generate.return_value = {"answer": "ok"}
        result = await w.workflow(self.g, "test", "u", [1], session=self.session,
                                  grants={"u": {"lookup_policy"}})
        self.assertEqual(result["source_ids"], ["4"])
        self.assertIn("rule", self.g.generate.call_args.args[0])
        self.session.call_tool.assert_awaited_once_with("lookup_policy", arguments={"query": "test"})

    async def test_tool_error(self):
        self.session.call_tool.return_value = Mock(isError=True)
        with self.assertRaises(RuntimeError):
            await w.workflow(self.g, "test", "u", [1], session=self.session,
                             grants={"u": {"lookup_policy"}})
        self.g.generate.assert_not_called()
