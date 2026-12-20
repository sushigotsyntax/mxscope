import unittest

import _bootstrap  # noqa: F401
from mx_message_validator import iban

# Published example IBANs (ISO 13616 registry examples / bank docs).
VALID = [
    "DE89370400440532013000",
    "GB29NWBK60161331926819",
    "FR1420041010050500013M02606",
    "NL91ABNA0417164300",
    "CH9300762011623852957",
    "ES9121000418450200051332",
]


class TestIban(unittest.TestCase):
    def test_valid_examples_pass_mod97(self):
        for value in VALID:
            with self.subTest(iban=value):
                self.assertTrue(iban.has_valid_format(value))
                self.assertTrue(iban.has_valid_length(value))
                self.assertEqual(iban.mod97(value), 1)
                self.assertTrue(iban.has_valid_checksum(value))

    def test_single_digit_change_breaks_checksum(self):
        self.assertFalse(iban.has_valid_checksum("DE89370400440532013001"))
        self.assertFalse(iban.has_valid_checksum("NL91ABNA0417164301"))

    def test_grouped_print_format_is_normalised(self):
        self.assertTrue(iban.has_valid_checksum("DE89 3704 0044 0532 0130 00"))

    def test_bad_format_rejected(self):
        for value in ["DE89", "123456789012345", "DE8937040044053201300!", ""]:
            with self.subTest(iban=value):
                self.assertFalse(iban.has_valid_format(value))
                self.assertFalse(iban.has_valid_checksum(value))

    def test_country_length_subset(self):
        self.assertEqual(iban.expected_length("DE89370400440532013000"), 22)
        # Truncated German IBAN: format ok, length wrong for DE.
        self.assertFalse(iban.has_valid_length("DE8937040044053201300"))
        # Country outside the documented subset: length not judged.
        self.assertIsNone(iban.expected_length("ZZ89370400440532013000"))
        self.assertTrue(iban.has_valid_length("ZZ89370400440532013000"))


if __name__ == "__main__":
    unittest.main()
