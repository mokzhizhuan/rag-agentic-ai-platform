"""Where a written answer spends its time, and that waiting is counted inside the steps of a Research run. Nothing about the text is logged."""
import json
import logging
import threading
import time
from contextlib import contextmanager
from contextvars import copy_context
from unittest import TestCase
from unittest.mock import patch

from chat import providers
from core import ai_resources


class LatencyTests(TestCase):
    def answer(self, stop_after=None):
        lines = [dict(message=dict(content="Blue")), dict(message=dict(content=" pumps")),
                 dict(done=True, done_reason="stop", load_duration=2_000_000, prompt_eval_count=900, prompt_eval_duration=7_000_000_000, eval_count=40, eval_duration=3_000_000_000)]

        class Reply:
            def raise_for_status(self):
                pass

            def iter_lines(self, **_):
                return iter(json.dumps(line).encode() for line in lines)

        @contextmanager
        def post(*_, **__):
            yield Reply()
        said = []
        with patch.dict("os.environ", AI_PROVIDER="ollama", RAG_AI_RESOURCES="0"), patch("requests.post", post), self.assertLogs("rag.operations", logging.INFO) as log:
            stream = providers._stream_once("What colour are the secret pumps?", [], [], "ollama")
            for text in stream:
                said.append(text)
                if len(said) == stop_after:
                    stream.close(); break
        found = [json.loads(r.getMessage()) for r in log.records]
        self.assertNotIn("pumps", json.dumps(found))
        return next(f for f in found if f["event"] == "ai.answer")

    def test_waiting_loading_reading_and_writing_are_apart(self):
        event = self.answer()
        self.assertEqual({k: event[k] for k in ("load_ms", "read_ms", "read_tokens", "write_ms", "tokens", "result")}, dict(load_ms=2, read_ms=7000, read_tokens=900, write_ms=3000, tokens=40, result="answered"))
        self.assertGreaterEqual(event["queue_ms"], 0)

    def test_a_closed_browser_is_a_cancellation(self):
        event = self.answer(stop_after=1)
        self.assertEqual((event["result"], "tokens" in event), ("cancelled", False))

    def test_waiting_inside_a_copied_context_still_counts(self):
        """The steps of a Research run each get a copy of the context."""
        turns, held = ai_resources.Turns(), threading.Event()

        def hold():
            with turns():
                held.set(); time.sleep(.2)
        with patch.object(ai_resources, "_short", turns), patch.dict("os.environ", RAG_AI_RESOURCES="0", RAG_SHORT_CALL_TURNS="1"):
            waited = ai_resources.count_waiting()
            other = threading.Thread(target=hold); other.start(); held.wait(5)

            def step():
                with ai_resources.short_call():
                    pass
            copy_context().run(step); other.join()
        self.assertGreater(waited[0], 100)
