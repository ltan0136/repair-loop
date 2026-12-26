import unittest

from more_itertools import all_unique


class Checks(unittest.TestCase):
    def test_unhashable_key_and_short_circuit(self):
        calls = []

        class Magnitude:
            def __len__(self):
                return 0

            def __call__(self, x):
                calls.append(x)
                return [abs(x)]

        self.assertFalse(all_unique(iter([1, -1, 2]), Magnitude()))
        self.assertEqual(calls, [1, -1])

    def test_hashable_default(self):
        self.assertTrue(all_unique([0, 1, 2]))
        self.assertFalse(all_unique([1, 2, 1]))
