import unittest
from collections import Counter
from random import Random

from forecast import duration, percentile, simulate


class ForecastTests(unittest.TestCase):
    def test_exact_capacity(self):
        self.assertEqual(duration(6, [2], Random(1)), 3)

    def test_idle_week(self):
        self.assertEqual(duration(1, [0, 1], Random(1)), 3)

    def test_impossible(self):
        with self.assertRaises(ValueError):
            duration(1, [0, 0], Random(1))

    def test_threshold(self):
        self.assertEqual(percentile(Counter({4: 2, 2: 8}), 80), 2)
        self.assertEqual(percentile(Counter({4: 2, 2: 8}), 81), 4)

    def test_models(self):
        counts, hours = simulate([(3, 3, 3)] * 5, [3], [5], 20, 42)
        self.assertEqual(counts, {2: 20})
        self.assertEqual(hours, {3: 20})
