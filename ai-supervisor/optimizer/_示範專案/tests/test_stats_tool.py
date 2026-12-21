import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from stats_tool import find_duplicates, moving_average, top_k  # noqa: E402


class TestFindDuplicates(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(find_duplicates([1, 2, 3, 2, 1, 5]), [1, 2])

    def test_none(self):
        self.assertEqual(find_duplicates([1, 2, 3]), [])

    def test_strings_order(self):
        self.assertEqual(find_duplicates(["b", "a", "b", "a", "a"]), ["b", "a"])


class TestMovingAverage(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(moving_average([1, 2, 3, 4], 2), [1.5, 2.5, 3.5])

    def test_window_too_big(self):
        self.assertEqual(moving_average([1, 2], 3), [])

    def test_bad_window(self):
        with self.assertRaises(ValueError):
            moving_average([1, 2], 0)


class TestTopK(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(top_k([5, 1, 9, 3], 2), [9, 5])

    def test_k_larger(self):
        self.assertEqual(top_k([2, 1], 5), [2, 1])


if __name__ == "__main__":
    unittest.main()
