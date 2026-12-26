from unittest import TestCase


class Checks(TestCase):
    def test_issue(self):
        from more_itertools import all_unique

        class Lower:
            def __bool__(self):
                return False

            def __call__(self, s):
                return s.lower()

        assert all_unique(["X", "x"], Lower()) is False, "duplicate keys should compare equal"
        assert all_unique(["X", "x"]) is True
