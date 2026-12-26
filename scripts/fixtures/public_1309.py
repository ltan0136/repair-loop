from unittest import TestCase


class Checks(TestCase):
    def test_issue(self):
        from more_itertools import bucket

        class Limit:
            def __bool__(self):
                return False

            def __call__(self, k):
                return k < 3

        b = bucket([2, 9], lambda x: x, validator=Limit())
        assert list(b[9]) == [], "falsey callable validator was ignored"
        assert list(b[2]) == [2]
