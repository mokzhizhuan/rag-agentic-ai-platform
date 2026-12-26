"""Several people at once: turns in order, and equal work done once per person. On real PostgreSQL."""
import threading
import time
from unittest.mock import patch

from django.test import TestCase

from core import ai_resources

from . import ai_search, model_router


class QueueTests(TestCase):
    cfg = dict(wait=5)

    def test_waiting_requests_are_served_in_the_order_they_came(self):
        served, waiting = [], []

        def wait(n):
            with ai_resources.inference_slot(self.cfg):
                served.append(n); time.sleep(.02)
        with ai_resources.inference_slot(self.cfg):
            for n in range(4):
                waiting.append(threading.Thread(target=wait, args=(n,))); waiting[-1].start(); time.sleep(.15)
            self.assertEqual(served, [])
        for t in waiting:
            t.join(5)
        self.assertEqual(served, [0, 1, 2, 3])

    def test_a_full_queue_gives_up_and_a_crash_frees_the_turn(self):
        with ai_resources.inference_slot(self.cfg):
            for wait in (0, 1):
                start = time.monotonic()
                with self.assertRaisesRegex(ai_resources.ResourceError, "busy"), ai_resources.inference_slot(dict(wait=wait)):
                    self.fail("two at once")
                self.assertLess(time.monotonic() - start, wait + .8)
        with self.assertRaises(KeyError), ai_resources.inference_slot(self.cfg):
            raise KeyError
        with ai_resources.inference_slot(dict(wait=0)):
            pass


class TurnTests(TestCase):
    def test_short_calls_never_overlap_and_keep_their_order(self):
        served, inside, most = [], [0], [0]

        def work(n):
            with ai_resources.short_call():
                inside[0] += 1; most[0] = max(most[0], inside[0])
                served.append(n); time.sleep(.02)
                inside[0] -= 1
        threads = []
        with patch.dict("os.environ", RAG_AI_RESOURCES="0"), ai_resources.short_call():
            for n in range(5):
                threads.append(threading.Thread(target=work, args=(n,))); threads[-1].start(); time.sleep(.03)
            self.assertEqual(served, [])
        [t.join(5) for t in threads]
        self.assertEqual((served, most[0]), ([0, 1, 2, 3, 4], 1))

    def test_a_failed_or_interrupted_call_passes_the_turn_on(self):
        turns = ai_resources.Turns()
        with self.assertRaises(KeyError), turns():
            raise KeyError
        with turns(), patch("threading.Event.wait", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt), turns():
            self.fail("two at once")
        with turns():
            pass
        self.assertFalse(turns.busy or turns.waiting)


class JudgementTests(TestCase):
    def setUp(self):
        ai_search.judgements.clear()
        self.addCleanup(ai_search.judgements.clear)
        self.calls, self.reply = [], .9
        case = self

        class Router:
            def generate(self, prompt, owner, **options):
                case.calls.append((owner, prompt))
                if isinstance(case.reply, Exception):
                    raise case.reply
                time.sleep(.1)
                return dict(answer="yes", probability=case.reply, route="local", tier="local", input_tokens=3, output_tokens=1, cost_micros=0, fallback_reason="")
        p = patch.object(model_router, "default_router", Router); p.start(); self.addCleanup(p.stop)

    def ask(self, prompt="Facts: 45 bar", owner="a", scored=True):
        generate, usage = ai_search.generator("How much?", owner, [1])
        return generate(prompt, scored) if scored else generate(prompt), usage["calls"]

    def test_equal_work_is_done_once_per_person(self):
        self.assertEqual([self.ask(), self.ask()], [(.9, 1), (.9, 0)])
        self.ask(owner="b"); self.ask(prompt="Facts: 54 bar")   # Another person, or a changed passage, never gets a kept reply.
        self.assertEqual(len(self.calls), 3)
        self.ask(scored=False); self.ask(scored=False)          # Written text is never reused.
        self.assertEqual(len(self.calls), 5)

    def test_simultaneous_equal_requests_share_one_call(self):
        got = []
        threads = [threading.Thread(target=lambda: got.append(self.ask()[0])) for _ in range(4)]
        [t.start() for t in threads]; [t.join(5) for t in threads]
        self.assertEqual((got, len(self.calls)), ([.9] * 4, 1))

    def test_a_failure_or_an_unusable_reply_is_not_kept(self):
        self.reply = None
        self.assertIsNone(self.ask()[0])
        self.reply = model_router.Cancelled("Cancelled")
        with self.assertRaises(model_router.Cancelled):
            self.ask()
        self.reply = .8
        self.assertEqual(self.ask()[0], .8)

    def test_it_can_be_switched_off(self):
        with patch.dict("os.environ", RAG_REUSE_JUDGEMENTS="0"):
            self.ask(); self.ask()
        self.assertEqual(len(self.calls), 2)
