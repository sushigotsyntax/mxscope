"""v4: pacs.004 returns, pain.008 direct debits, pacs.028 status
requests, camt.052 interim reports (MXV054-MXV065)."""

import unittest
from datetime import datetime, timezone

import _bootstrap
from mx_message_validator import __version__, validate_text

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
S = _bootstrap.SAMPLES


def load(name: str) -> str:
    return (S / name).read_text(encoding="utf-8")


def ids(xml: str, **kwargs) -> list[str]:
    return [f.rule_id for f in validate_text(xml, now=NOW, **kwargs).findings]


PACS004 = load("valid-pacs004.xml")
PAIN008 = load("valid-pain008.xml")
PACS028 = load("valid-pacs028.xml")
CAMT052 = load("valid-camt052.xml")


class TestValidSamples(unittest.TestCase):
    def test_version_bumped(self):
        self.assertEqual(__version__, "0.4.0")

    def test_pacs004_valid_cross_border(self):
        result = validate_text(PACS004, now=NOW)
        self.assertTrue(result.valid, result.findings)
        self.assertEqual(result.message_type, "pacs.004.001.10")
        self.assertEqual(result.profile, "cross-border")

    def test_pain008_valid_sepa(self):
        result = validate_text(PAIN008, now=NOW)
        self.assertTrue(result.valid, result.findings)
        self.assertEqual(result.message_type, "pain.008.001.08")
        self.assertEqual(result.profile, "sepa")
        self.assertTrue(any("SDD" in label
                            for label in result.validated_against))

    def test_pacs028_valid(self):
        result = validate_text(PACS028, now=NOW)
        self.assertTrue(result.valid, result.findings)
        self.assertEqual(result.message_type, "pacs.028.001.03")

    def test_camt052_valid(self):
        result = validate_text(CAMT052, now=NOW)
        self.assertTrue(result.valid, result.findings)
        self.assertEqual(result.message_type, "camt.052.001.08")


class TestPacs004Return(unittest.TestCase):
    def test_mxv054_original_message_reference(self):
        xml = PACS004.replace("<OrgnlMsgId>PACS-2026-0001</OrgnlMsgId>", "")
        self.assertIn("MXV054", ids(xml))
        xml = PACS004.replace(
            "<OrgnlMsgNmId>pacs.008.001.08</OrgnlMsgNmId>", "")
        self.assertIn("MXV054", ids(xml))

    def test_mxv055_reason_required(self):
        self.assertEqual(
            ids(load("invalid-return-no-reason.xml")), ["MXV055"])

    def test_mxv056_returned_not_more_than_original(self):
        xml = (PACS004
               .replace("<CtrlSum>4990.00</CtrlSum>",
                        "<CtrlSum>5001.00</CtrlSum>")
               .replace(">4990.00</RtrdIntrBkSttlmAmt>",
                        ">5001.00</RtrdIntrBkSttlmAmt>"))
        self.assertIn("MXV056", ids(xml))

    def test_mxv056_equal_amount_is_fine(self):
        xml = (PACS004
               .replace("<CtrlSum>4990.00</CtrlSum>",
                        "<CtrlSum>5000.00</CtrlSum>")
               .replace(">4990.00</RtrdIntrBkSttlmAmt>",
                        ">5000.00</RtrdIntrBkSttlmAmt>"))
        self.assertNotIn("MXV056", ids(xml))

    def test_mxv057_original_transaction_reference(self):
        xml = PACS004.replace(
            "<OrgnlEndToEndId>ORDER-7001</OrgnlEndToEndId>", "")
        self.assertIn("MXV057", ids(xml))
        # OrgnlTxId alone also satisfies the rule.
        xml = xml.replace(
            "<OrgnlUETR>", "<OrgnlTxId>TX-1</OrgnlTxId><OrgnlUETR>")
        self.assertNotIn("MXV057", ids(xml))

    def test_cbpr_one_transaction_applies(self):
        tx = PACS004[PACS004.index("<TxInf>"):PACS004.index("</TxInf>") + 8]
        xml = (PACS004.replace("</PmtRtr>", tx + "</PmtRtr>")
               .replace("<NbOfTxs>1</NbOfTxs>", "<NbOfTxs>2</NbOfTxs>")
               .replace("<CtrlSum>4990.00</CtrlSum>",
                        "<CtrlSum>9980.00</CtrlSum>")
               .replace("<RtrId>RTR-7001</RtrId>", "<RtrId>RTR-7002</RtrId>", 1))
        self.assertIn("MXV052", ids(xml, profile="cross-border"))


class TestPain008DirectDebit(unittest.TestCase):
    def test_mxv058_method_and_sequence(self):
        self.assertIn("MXV058", ids(PAIN008.replace(
            "<PmtMtd>DD</PmtMtd>", "<PmtMtd>TRF</PmtMtd>")))
        self.assertIn("MXV058", ids(PAIN008.replace(
            "<SeqTp>RCUR</SeqTp>", "<SeqTp>XXXX</SeqTp>")))
        self.assertIn("MXV058", ids(PAIN008.replace(
            "<SeqTp>RCUR</SeqTp>", "")))

    def test_mxv059_mandate(self):
        self.assertEqual(
            ids(load("invalid-direct-debit-no-mandate.xml")), ["MXV059"])
        self.assertIn("MXV059", ids(PAIN008.replace(
            "<DtOfSgntr>2026-06-01</DtOfSgntr>", "")))
        self.assertIn("MXV059", ids(PAIN008.replace(
            "2026-06-01", "2027-06-01")))  # signed in the future

    def test_mxv060_creditor_scheme_id(self):
        xml = PAIN008.replace("<Id>NL98ZZZ123456780001</Id>", "")
        self.assertIn("MXV060", ids(xml))

    def test_mxv061_collection_date_present(self):
        self.assertIn("MXV061", ids(PAIN008.replace(
            "<ReqdColltnDt>2027-01-15</ReqdColltnDt>", "")))
        self.assertIn("MXV061", ids(PAIN008.replace(
            "2027-01-15", "15/01/2027")))

    def test_mxv062_collection_date_not_past_warning(self):
        result = validate_text(
            PAIN008.replace("2027-01-15", "2026-12-01"), now=NOW)
        self.assertIn("MXV062", [f.rule_id for f in result.findings])
        self.assertTrue(result.valid)  # warning only

    def test_sepa_profile_overlays_apply(self):
        # Non-EUR collection under explicit sepa profile -> MXV039.
        xml = PAIN008.replace('Ccy="EUR">49.99', 'Ccy="USD">49.99')
        self.assertIn("MXV039", ids(xml, profile="sepa"))
        # SHAR charges -> MXV040.
        xml = PAIN008.replace("<ChrgBr>SLEV</ChrgBr>",
                              "<ChrgBr>SHAR</ChrgBr>")
        self.assertIn("MXV040", ids(xml, profile="sepa"))


class TestPacs028StatusRequest(unittest.TestCase):
    def test_mxv063_original_message_reference(self):
        xml = PACS028.replace("<OrgnlMsgId>PACS-2026-0001</OrgnlMsgId>", "")
        self.assertIn("MXV063", ids(xml))

    def test_mxv064_transaction_reference(self):
        self.assertEqual(
            ids(load("invalid-status-request-no-reference.xml")),
            ["MXV064"])

    def test_uetr_alone_satisfies_mxv064(self):
        xml = PACS028.replace(
            "<OrgnlEndToEndId>ORDER-7001</OrgnlEndToEndId>", "")
        self.assertNotIn("MXV064", ids(xml))

    def test_bad_uetr_format(self):
        xml = PACS028.replace(
            "3f6b2c8e-1a4d-4e5f-9b0c-1234567890ab", "not-a-uuid")
        self.assertIn("MXV022", ids(xml))


class TestCamt052InterimReport(unittest.TestCase):
    def test_mxv065_final_balance_warns(self):
        result = validate_text(
            load("warning-interim-final-balance.xml"), now=NOW)
        self.assertEqual([f.rule_id for f in result.findings], ["MXV065"])
        self.assertTrue(result.valid)  # warning only

    def test_statement_rules_reused(self):
        # Account identification (MXV031) and entry count (MXV038).
        xml = CAMT052.replace(
            "<Acct><Id><IBAN>DE89370400440532013000</IBAN></Id>"
            "<Ccy>EUR</Ccy></Acct>", "<Acct/>")
        self.assertIn("MXV031", ids(xml))
        xml = CAMT052.replace("<NbOfNtries>1</NbOfNtries>",
                              "<NbOfNtries>5</NbOfNtries>")
        self.assertIn("MXV038", ids(xml))


if __name__ == "__main__":
    unittest.main()
