"""Per-rule tests.  Each test mutates a known-valid sample in one way
and asserts the expected rule fires (with an injected fixed clock, so
date rules never depend on when the suite runs)."""

import unittest
from datetime import datetime, timezone

import _bootstrap
from mx_message_validator import validate_bytes, validate_text

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
PAIN = (_bootstrap.SAMPLES / "valid-pain001.xml").read_text(encoding="utf-8")
PACS = (_bootstrap.SAMPLES / "valid-pacs008.xml").read_text(encoding="utf-8")


def rule_ids(xml: str) -> list[str]:
    result = validate_text(xml, now=NOW)
    return [f.rule_id for f in result.findings]


class TestSamples(unittest.TestCase):
    def test_valid_samples_have_no_findings(self):
        for name in ("valid-pain001.xml", "valid-pacs008.xml"):
            with self.subTest(sample=name):
                data = (_bootstrap.SAMPLES / name).read_bytes()
                result = validate_bytes(data, now=NOW)
                self.assertTrue(result.valid, result.findings)
                self.assertEqual(result.findings, [])

    def test_invalid_samples_trigger_exactly_their_rule(self):
        expected = {
            "invalid-iban-checksum.xml": ["MXV016"],
            "invalid-ctrl-sum.xml": ["MXV008"],
            "invalid-missing-creditor-name.xml": ["MXV014"],
            "invalid-duplicate-end-to-end.xml": ["MXV021"],
        }
        for name, rules in expected.items():
            with self.subTest(sample=name):
                data = (_bootstrap.SAMPLES / name).read_bytes()
                result = validate_bytes(data, now=NOW)
                self.assertFalse(result.valid)
                self.assertEqual([f.rule_id for f in result.findings], rules)


class TestPipelineRules(unittest.TestCase):
    def test_mxv001_malformed_xml(self):
        self.assertEqual(rule_ids("<Document><oops></Document>"), ["MXV001"])

    def test_mxv002_doctype_and_xxe_rejected(self):
        xxe = (
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE Document [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>\n'
            + PAIN.split("\n", 2)[2].replace("Mira Kapoor", "&xxe;", 1)
        )
        self.assertEqual(rule_ids(xxe), ["MXV002"])

    def test_mxv002_billion_laughs_rejected(self):
        laughs = (
            '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
            '<!ENTITY lol2 "&lol;&lol;&lol;">]><Document>&lol2;</Document>'
        )
        self.assertEqual(rule_ids(laughs), ["MXV002"])

    def test_mxv003_unsupported_version(self):
        old = PAIN.replace("pain.001.001.09", "pain.001.001.03")
        self.assertEqual(rule_ids(old), ["MXV003"])

    def test_mxv003_no_namespace(self):
        self.assertEqual(rule_ids("<Document/>"), ["MXV003"])

    def test_oversized_input_raises(self):
        with self.assertRaises(ValueError):
            validate_bytes(b"x" * 100, max_bytes=10)


class TestHeaderRules(unittest.TestCase):
    def test_mxv004_msg_id_missing_and_too_long(self):
        self.assertIn("MXV004", rule_ids(PAIN.replace("<MsgId>MSG-2026-0001</MsgId>", "")))
        self.assertIn("MXV004", rule_ids(PAIN.replace("MSG-2026-0001", "X" * 36)))

    def test_mxv005_cre_dt_tm_unparseable(self):
        self.assertIn("MXV005", rule_ids(PAIN.replace("2026-12-20T09:30:00+01:00", "yesterday")))

    def test_mxv006_cre_dt_tm_in_future_is_warning(self):
        result = validate_text(
            PAIN.replace("2026-12-20T09:30:00+01:00", "2027-06-01T09:30:00+01:00"),
            now=NOW,
        )
        self.assertEqual([f.rule_id for f in result.findings], ["MXV006"])
        self.assertTrue(result.valid)  # warning only

    def test_mxv007_nb_of_txs_mismatch(self):
        self.assertIn("MXV007", rule_ids(PAIN.replace("<NbOfTxs>2</NbOfTxs>", "<NbOfTxs>3</NbOfTxs>")))

    def test_mxv008_ctrl_sum_decimal_exactness(self):
        # 0.10 + 0.20 == 0.30 exactly in Decimal, not in float.
        xml = PAIN.replace("1250.00", "0.10").replace("49.99", "0.20").replace("1299.99", "0.30")
        self.assertNotIn("MXV008", rule_ids(xml))
        xml = xml.replace("<CtrlSum>0.30</CtrlSum>", "<CtrlSum>0.31</CtrlSum>")
        self.assertIn("MXV008", rule_ids(xml))

    def test_mxv008_ctrl_sum_absent_is_fine(self):
        self.assertNotIn("MXV008", rule_ids(PAIN.replace("<CtrlSum>1299.99</CtrlSum>", "")))


class TestTransactionRules(unittest.TestCase):
    def test_mxv009_zero_and_negative_amount(self):
        xml = PAIN.replace("1250.00", "0.00").replace("1299.99", "49.99")
        self.assertIn("MXV009", rule_ids(xml))

    def test_mxv010_too_many_decimals_for_eur_and_jpy(self):
        xml = PAIN.replace("1250.00", "1250.001").replace("1299.99", "1299.991")
        self.assertIn("MXV010", rule_ids(xml))
        jpy = PAIN.replace('Ccy="EUR">1250.00', 'Ccy="JPY">1250.00')
        self.assertIn("MXV010", rule_ids(jpy))

    def test_mxv011_currency_format(self):
        self.assertIn("MXV011", rule_ids(PAIN.replace('Ccy="EUR">1250.00', 'Ccy="eur">1250.00')))

    def test_mxv012_unknown_currency_is_warning(self):
        result = validate_text(PAIN.replace('Ccy="EUR">1250.00', 'Ccy="XXX">1250.00'), now=NOW)
        self.assertIn("MXV012", [f.rule_id for f in result.findings])
        self.assertTrue(result.valid)

    def test_mxv013_debtor_name_missing(self):
        self.assertIn("MXV013", rule_ids(PAIN.replace("<Dbtr><Nm>Mira Kapoor</Nm></Dbtr>", "<Dbtr/>")))

    def test_mxv014_creditor_name_too_long(self):
        self.assertIn("MXV014", rule_ids(PAIN.replace("Jonas Weber", "J" * 141)))

    def test_mxv015_iban_wrong_length_for_country(self):
        self.assertIn("MXV015", rule_ids(PAIN.replace("NL91ABNA0417164300", "NL91ABNA041716430")))

    def test_mxv017_bic_format(self):
        self.assertIn("MXV017", rule_ids(PAIN.replace("ABNANL2A", "ABNA-NL")))
        self.assertNotIn("MXV017", rule_ids(PAIN.replace("ABNANL2A", "ABNANL2AXXX")))

    def test_mxv018_charge_bearer_enum(self):
        self.assertIn("MXV018", rule_ids(PAIN.replace("<ChrgBr>SLEV</ChrgBr>", "<ChrgBr>XXXX</ChrgBr>")))
        self.assertIn("MXV018", rule_ids(PACS.replace("<ChrgBr>SHAR</ChrgBr>", "<ChrgBr>OUR</ChrgBr>", 1)))

    def test_mxv019_execution_date_missing(self):
        self.assertIn("MXV019", rule_ids(PAIN.replace("<ReqdExctnDt><Dt>2027-01-15</Dt></ReqdExctnDt>", "")))

    def test_mxv020_execution_date_in_past_is_warning(self):
        result = validate_text(PAIN.replace("2027-01-15", "2026-01-15"), now=NOW)
        self.assertEqual([f.rule_id for f in result.findings], ["MXV020"])
        self.assertTrue(result.valid)

    def test_mxv021_notprovided_may_repeat(self):
        xml = PAIN.replace("INV-1001", "NOTPROVIDED").replace("INV-1002", "NOTPROVIDED")
        self.assertNotIn("MXV021", rule_ids(xml))

    def test_mxv022_uetr_must_be_uuid(self):
        self.assertIn("MXV022", rule_ids(PACS.replace("3f6b2c8e-1a4d-4e5f-9b0c-1234567890ab", "not-a-uuid")))

    def test_mxv023_remittance_too_long(self):
        self.assertIn("MXV023", rule_ids(PAIN.replace("Invoice 1001 - design work", "x" * 141)))

    def test_mxv024_end_to_end_missing(self):
        self.assertIn("MXV024", rule_ids(PACS.replace("<EndToEndId>ORDER-7001</EndToEndId>", "")))


if __name__ == "__main__":
    unittest.main()
