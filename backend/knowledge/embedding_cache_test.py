import threading
import unittest
from time import sleep

from .embedding_cache import VectorCache


class SharedRequestTests(unittest.TestCase):
    def run_together(self, owners, embed):
        cache, results = VectorCache(), []

        def ask(owner):
            try:
                results.append(cache.get_many(owner, "p", "m", ["same question"], embed))
            except RuntimeError as error:
                results.append(error)
        threads = [threading.Thread(target=ask, args=(o,)) for o in owners]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(cache.running, {})
        return results

    def test_one_person_asking_twice_at_once_embeds_once_and_two_people_never_share(self):
        calls = []

        def embed(texts):
            calls.append(texts); sleep(.1)
            return [[1.0]] * len(texts)
        self.assertEqual(self.run_together(["a"] * 4, embed), [[[1.0]]] * 4)
        self.assertEqual(len(calls), 1)
        self.run_together(["a", "b"], embed)
        self.assertEqual(len(calls), 3)

    def test_a_failure_is_not_shared(self):
        calls = []

        def embed(texts):
            calls.append(1); sleep(.05)
            if len(calls) == 1:
                raise RuntimeError("down")
            return [[1.0]]
        results = self.run_together(["a", "a"], embed)
        self.assertEqual(sorted(type(r).__name__ for r in results), ["RuntimeError", "list"])
