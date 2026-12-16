from unittest import TestCase
from .privacy import sanitize_metadata, sanitize_nodes
from .stream_outcome import observe_stream

class CompatibilityTests(TestCase):
    def test_five_engines(self):
        for engine in ("custom", "langchain", "langgraph", "llamaindex", "langflow"):
            self.assertEqual(sanitize_metadata({"engine": engine}), {"engine": engine})

    def test_interrupted_is_allowlisted(self):
        self.assertEqual(sanitize_metadata({"status": "interrupted"}), {"status": "interrupted"})

    def test_private_metadata_removed(self):
        self.assertEqual(sanitize_metadata({"engine":"langflow","question":"private","owner_sub":"private","execution_path":["router","private"]}), {"engine":"langflow","execution_path":["router"]})

    def test_invalid_stored_metadata(self):
        self.assertEqual(sanitize_metadata(None), {})
        self.assertEqual(sanitize_nodes("router"), [])

    def outcome(self, frames, stop=False, telemetry=None):
        results = []
        stream = observe_stream(iter(frames), telemetry or {}, results.append)
        if stop:
            next(stream)
            stream.close()
        else:
            list(stream)
        self.assertEqual(len(results), 1)
        return results[0]

    def test_disconnect_before_terminal(self):
        self.assertEqual(self.outcome(["event: token\n"], True), "interrupted")

    def test_done_then_disconnect(self):
        self.assertEqual(self.outcome(["event: done\n"], True), "success")

    def test_error_then_disconnect(self):
        self.assertEqual(self.outcome(["event: error\n"], True), "error")

    def test_tool_failure(self):
        self.assertEqual(self.outcome(["event: done\n"], True, {"tool_failed":True}), "error")

    def test_eof_without_terminal(self):
        self.assertEqual(self.outcome(["event: token\n"]), "error")

    def test_inner_generator_closed_first(self):
        order = []
        def inner():
            try:
                yield "event: token\n"
            finally:
                order.append("closed")
        stream = observe_stream(inner(), {}, order.append)
        next(stream)
        stream.close()
        self.assertEqual(order, ["closed", "interrupted"])
