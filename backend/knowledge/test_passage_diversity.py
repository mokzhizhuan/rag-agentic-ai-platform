import unittest
from types import SimpleNamespace
from .passage_diversity import diversify


def row(distance, *embedding):
    return SimpleNamespace(distance=distance, embedding=embedding)


class DiversityTests(unittest.TestCase):
    def setUp(self):
        self.a = row(.1, .9, .43589)
        self.b = row(.101, .899, .43795)
        self.c = row(.2, .8, -.6)
        self.pool = [self.a, self.b, self.c]

    def test_distinct_support(self):
        self.assertEqual(diversify(self.pool, 2, .15), [self.a, self.c])

    def test_relevance_only(self):
        self.assertEqual(diversify(self.pool, 2, .15, 1), self.pool[:2])

    def test_threshold_first(self):
        self.assertEqual(diversify(self.pool, 2, .85), self.pool[:2])

    def test_bad_vectors(self):
        self.assertEqual(diversify([row(.1, 0), row(.2, float('nan'))], 2, .15), [])

    def test_bad_distances(self):
        self.assertEqual(diversify([row(None, 1), row(float('nan'), 1)], 2, .15), [])

    def test_stable_tie(self):
        other = row(.1, 1, 0)
        self.assertIs(diversify([self.a, other], 1, .15)[0], self.a)

    def test_mismatched_dimensions(self):
        with self.assertRaises(ValueError):
            diversify([self.a, row(.2, 1)], 2, .15)

    def test_empty(self):
        self.assertEqual(diversify([], 2, .15), [])
