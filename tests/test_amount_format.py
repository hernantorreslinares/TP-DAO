import unittest

from inventario.amount_format import (format_cents, format_money_input,
                                      group_digits, money_to_cents, parse_grouped_int)


class AmountFormatTests(unittest.TestCase):
    def test_live_grouping_and_pesos_conversion(self):
        self.assertEqual(group_digits("1000000"), "1.000.000")
        self.assertEqual(format_money_input("1234567,89"), "1.234.567,89")
        self.assertEqual(money_to_cents("1.234,50", "Precio"), 123450)
        self.assertEqual(money_to_cents("55", "Pago", True), 5500)
        self.assertEqual(format_cents(123450), "$1.234,50")
        self.assertEqual(format_cents(-5500), "-$55,00")
        self.assertEqual(parse_grouped_int("1.000", "Cantidad"), 1000)

    def test_invalid_money_and_quantities_are_rejected(self):
        for value in ("1.23,45", "10,999", "-5", "abc"):
            with self.assertRaises(ValueError):
                money_to_cents(value, "Precio")
        with self.assertRaises(ValueError):
            money_to_cents("0", "Pago", True)
        with self.assertRaises(ValueError):
            parse_grouped_int("1.20", "Cantidad")


if __name__ == "__main__":
    unittest.main()
