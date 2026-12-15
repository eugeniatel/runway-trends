"""Single-question D42 planning examples. No audit records."""

from fractions import Fraction
from math import comb, fsum
import unittest

from runway_core.evaluation.reliability import binomial_lower, finite_zero_error


class Limits(unittest.TestCase):
    def test_d42_independent_accepted_positives(self):
        for n, expected in ((12, .7790778080544442), (59, .950492390111773),
                            (299, .9900308532071007)):
            example = binomial_lower(n, n)
            self.assertEqual(example["status"], "rehearsal")
            self.assertIsNone(example["event_id"])
            self.assertAlmostEqual(example["lower"], expected, places=14)
            self.assertAlmostEqual(example["lower"] ** n, .05, places=14)

    def test_general_success_counts_invert_the_one_sided_tail(self):
        for confidence in (.04, .5, .95, .999):
            for n, x in ((1, 1), (2, 1), (7, 2), (7, 6), (14, 7), (120, 112), (1000, 10)):
                p = binomial_lower(x, n, confidence=confidence)["lower"]
                # Sum small cases independently, avoiding underflow for rare trials.
                if n > 120:
                    tail = 1 - fsum(comb(n, k) * p**k * (1 - p)**(n - k) for k in range(x))
                else:
                    tail = fsum(comb(n, k) * p**k * (1 - p)**(n - k) for k in range(x, n + 1))
                self.assertAlmostEqual(tail, 1 - confidence, places=12)
        self.assertEqual(binomial_lower(0, 10)["lower"], 0)

    def test_d42_one_fixed_question_on_32_of_62_looks(self):
        example = finite_zero_error(62, 32)
        self.assertEqual(example["upper_errors"], 3)
        self.assertEqual(example["first_ruled_out"], 4)
        self.assertAlmostEqual(example["p_zero_at_upper"], .10735060814383923, places=15)
        self.assertAlmostEqual(example["p_zero_at_first_ruled_out"], .04912654948955355, places=15)
        self.assertGreater(finite_zero_error(62, 31)["upper_errors"], 3)

    def test_finite_exact_discreteness_and_census(self):
        self.assertEqual(finite_zero_error(20, 19)["first_ruled_out"], 1)  # exactly 1/20
        for population in range(1, 15):
            for n in range(1, population + 1):
                # Count configurations of errors outside the sample.
                rejected = [e for e in range(1, population + 1)
                            if Fraction(comb(population - n, e), comb(population, e)) <= Fraction(1, 20)]
                self.assertEqual(finite_zero_error(population, n)["upper_errors"], min(rejected) - 1)

    def test_empty_and_invalid_assumptions(self):
        self.assertIsNone(binomial_lower(0, 0)["lower"])
        self.assertIsNone(binomial_lower(0, 0)["estimate"])
        self.assertIsNone(finite_zero_error(0, 0)["upper_errors"])
        self.assertIsNone(finite_zero_error(62, 0)["first_ruled_out"])
        for fn in (binomial_lower, finite_zero_error):
            for value in (True, 1.0, "1", -1, None):
                for args in ((value, 1), (1, value)):
                    with self.assertRaises(ValueError):
                        fn(*args)
            for level in (0, 1, None, True, .0, -1, 95, ".95", float("nan"), float("inf")):
                with self.assertRaises(ValueError):
                    fn(1, 1, confidence=level)
        with self.assertRaises(ValueError):
            binomial_lower(5, 4)
        with self.assertRaises(ValueError):
            finite_zero_error(4, 5)
