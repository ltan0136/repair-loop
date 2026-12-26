import unittest

from more_itertools import chunked_even


class Checks(unittest.TestCase):
    def test_no_read(self):
        def watched():
            self.fail("the generator was advanced")
            yield 1

        self.assertEqual(list(chunked_even(watched(), 0)), [])
        with self.assertRaisesRegex(ValueError, "^n must be at least 0$"):
            list(chunked_even(watched(), -5))

    def test_regular_sizes(self):
        self.assertEqual(list(chunked_even(iter(range(5)), 2)), [[0, 1], [2, 3], [4]])
        self.assertEqual(list(chunked_even([1, 2], 1)), [[1], [2]])
