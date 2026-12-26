from unittest import TestCase


class Checks(TestCase):
    def test_issue(self):
        from more_itertools import chunked_even

        a = iter("abc")
        assert list(chunked_even(a, 0)) == [], "zero size must give no chunks"
        assert list(a) == list("abc")
        a = iter("abc")
        try:
            list(chunked_even(a, -3))
        except ValueError as e:
            assert "n must be at least 0" in str(e)
        else:
            raise AssertionError("negative size")
        assert list(a) == list("abc")
