import unittest
from itertools import count, islice

from more_itertools import replace


class Checks(unittest.TestCase):
    def test_empty_single_pass(self):
        for stream in (iter([]), (item for item in ())):

            def unexpected(*args):
                self.fail("predicate observed a phantom window")

            self.assertEqual(list(replace(stream, unexpected, [9], window_size=3)), [])

    def test_nonempty_single_pass(self):
        source = iter([5, 6, 7])
        self.assertEqual(list(replace(source, lambda *a: False, [], window_size=2)), [5, 6, 7])

    def test_lazy_stream(self):
        output = replace(count(), lambda *a: False, [1], window_size=3)
        self.assertEqual(list(islice(output, 4)), [0, 1, 2, 3])

    def test_invalid_window_still_raises(self):
        with self.assertRaises(ValueError):
            list(replace([], lambda *a: False, [], window_size=0))
