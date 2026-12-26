import unittest

from more_itertools import bucket


class Checks(unittest.TestCase):
    def test_selective_validator(self):
        class Odd:
            def __len__(self):
                return 0

            def __call__(self, key):
                return key % 2 == 1

        view = bucket([1, 2, 1, 3], key=lambda x: x, validator=Odd())
        self.assertEqual(list(view[2]), [])
        self.assertEqual(list(view[1]), [1, 1])
        self.assertEqual(list(view[3]), [3])

    def test_default(self):
        self.assertEqual(list(bucket([None, 0], key=lambda x: x)[None]), [None])
