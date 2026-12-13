import unittest
from datetime import datetime

from photo_curator.scope import parse_range

NOW = datetime(2026, 12, 13, 10, 0)  # Sunday


class ScopeTests(unittest.TestCase):
    def test_yesterday(self):
        start, end = parse_range("yesterday", now=NOW)
        self.assertEqual(start, datetime(2026, 12, 12))
        self.assertEqual(end, datetime(2026, 12, 13))

    def test_iso_range(self):
        start, end = parse_range("2026-12-12 to 2026-12-13", now=NOW)
        self.assertEqual(start, datetime(2026, 12, 12))
        self.assertEqual(end, datetime(2026, 12, 14))

    def test_last_days(self):
        start, end = parse_range("last 3 days", now=NOW)
        self.assertEqual(start, datetime(2026, 12, 11))
        self.assertEqual(end, datetime(2026, 12, 14))

    def test_last_saturday(self):
        start, end = parse_range("last saturday", now=NOW)
        self.assertEqual(start, datetime(2026, 12, 12))
        self.assertEqual(end, datetime(2026, 12, 13))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            parse_range("some time in the summer", now=NOW)


if __name__ == "__main__":
    unittest.main()
