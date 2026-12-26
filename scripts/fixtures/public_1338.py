from unittest import TestCase


class Checks(TestCase):
    def test_issue(self):
        from more_itertools import replace

        calls = []

        def f(*a):
            calls.append(a)
            return False

        for n in (2, 4):
            assert list(replace([], f, [7], window_size=n)) == [], "unexpected padding"
        assert not calls
        assert list(replace([1], f, [], window_size=2)) == [1]
