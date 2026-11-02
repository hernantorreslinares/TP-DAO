import unittest

from inventario.date_format import parse_visible_date, visible_date


class DateFormatTests(unittest.TestCase):
    def test_visible_date_is_converted_for_sqlite_and_back(self):
        self.assertEqual(parse_visible_date("25-10-2026"), "2026-10-25")
        self.assertEqual(visible_date("2026-10-25"), "25-10-2026")
        self.assertEqual(visible_date("2026-10-25 19:12:05"), "25-10-2026 19:12:05")
        self.assertIsNone(parse_visible_date(""))

    def test_invalid_dates_are_rejected(self):
        for value in ("2026-10-25", "1-1-2026", "31-02-2026"):
            with self.assertRaisesRegex(ValueError, "DD-MM-AAAA"):
                parse_visible_date(value)


if __name__ == "__main__":
    unittest.main()
