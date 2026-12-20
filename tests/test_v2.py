"""v2: new message types, scheme profiles, camt accounting equation."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone

import _bootstrap
from mx_message_validator import validate_bytes, validate_text
from mx_message_validator.cli import main

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
S = _bootstrap.SAMPLES


def load(name: str) -> str:
    return (S / name).read_text(encoding="utf-8")


def ids(xml: str, **kwargs) -> list[str]:
    return [f.rule_id for f in validate_text(xml, now=NOW, **kwargs).findings]


PAIN = load("valid-pain001.xml")
PACS = load("valid-pacs008.xml")
PACS002 = load("valid-pacs002.xml")
PAIN002 = load("valid-pain002.xml")
COV = load("valid-pacs009-cov.xml")
CAMT053 = load("valid-camt053.xml")
CAMT054 = load("valid-camt054.xml")


class TestNewSamples(unittest.TestCase):
    def test_valid_new_samples_have_no_findings(self):
        for name in (
            "valid-pacs002.xml", "valid-pain002.xml", "valid-pacs009-cov.xml",
            "valid-camt053.xml", "valid-camt054.xml",
        ):
            with self.subTest(sample=name):
                result = validate_bytes((S / name).read_bytes(), now=NOW)
                self.assertTrue(result.valid, result.findings)
                self.assertEqual(result.findings, [])

    def test_invalid_new_samples_trigger_their_rule(self):
        expected = {
            "invalid-rjct-no-reason.xml": ["MXV026"],
            "invalid-balance-equation.xml": ["MXV037"],
            "invalid-cov-missing-creditor.xml": ["MXV030"],
            "invalid-sepa-non-eur.xml": ["MXV039", "MXV039"],
        }
        for name, rules in expected.items():
            with self.subTest(sample=name):
                result = validate_bytes((S / name).read_bytes(), now=NOW)
                self.assertFalse(result.valid)
                self.assertEqual([f.rule_id for f in result.findings], rules)

    def test_pacs009_variant_reported(self):
        result = validate_text(COV, now=NOW)
        self.assertEqual(result.variant, "COV")
        core = COV[COV.index("<UndrlygCstmrCdtTrf>"):COV.index("</UndrlygCstmrCdtTrf>") + len("</UndrlygCstmrCdtTrf>")]
        result = validate_text(COV.replace(core, ""), now=NOW)
        self.assertEqual(result.variant, "core")
        self.assertTrue(result.valid, result.findings)  # core is legitimate


class TestStatusRules(unittest.TestCase):
    def test_mxv025_unknown_status_code(self):
        self.assertIn("MXV025", ids(PACS002.replace("<TxSts>ACSC</TxSts>", "<TxSts>XXXX</TxSts>")))
        self.assertIn("MXV025", ids(PAIN002.replace("<GrpSts>ACCP</GrpSts>", "<GrpSts>DONE</GrpSts>")))

    def test_mxv026_group_rejection_needs_reason(self):
        xml = PAIN002.replace("<GrpSts>ACCP</GrpSts>", "<GrpSts>RJCT</GrpSts>")
        self.assertIn("MXV026", ids(xml))

    def test_mxv027_original_reference_required(self):
        self.assertIn("MXV027", ids(PACS002.replace("<OrgnlMsgId>PACS-2026-0001</OrgnlMsgId>", "")))
        self.assertIn("MXV027", ids(PACS002.replace("<OrgnlMsgNmId>pacs.008.001.08</OrgnlMsgNmId>", "")))

    def test_mxv028_original_end_to_end_required(self):
        self.assertIn("MXV028", ids(PACS002.replace("<OrgnlEndToEndId>ORDER-7001</OrgnlEndToEndId>", "")))
        self.assertIn("MXV028", ids(PAIN002.replace("<OrgnlEndToEndId>INV-1001</OrgnlEndToEndId>", "")))

    def test_header_rules_reused_on_status_reports(self):
        self.assertIn("MXV004", ids(PACS002.replace("<MsgId>STS-2026-0001</MsgId>", "")))


class TestPacs009Rules(unittest.TestCase):
    def test_mxv029_agent_bics_required(self):
        xml = COV.replace("<InstgAgt><FinInstnId><BICFI>DEUTDEFF</BICFI></FinInstnId></InstgAgt>", "")
        self.assertIn("MXV029", ids(xml))

    def test_mxv017_bic_format_reused(self):
        self.assertIn("MXV017", ids(COV.replace(
            "<InstgAgt><FinInstnId><BICFI>DEUTDEFF</BICFI>",
            "<InstgAgt><FinInstnId><BICFI>DEUT-DE</BICFI>")))

    def test_mxv030_underlying_debtor_required(self):
        self.assertIn("MXV030", ids(COV.replace("<Dbtr><Nm>Mira Kapoor</Nm></Dbtr>", "<Dbtr/>")))

    def test_amount_and_count_rules_reused(self):
        self.assertIn("MXV007", ids(COV.replace("<NbOfTxs>1</NbOfTxs>", "<NbOfTxs>2</NbOfTxs>")))
        self.assertIn("MXV009", ids(COV.replace(">5000.00<", ">0.00<")))


class TestCamtRules(unittest.TestCase):
    def test_mxv031_account_identification_required(self):
        xml = CAMT053.replace("<Acct><Id><IBAN>DE89370400440532013000</IBAN></Id><Ccy>EUR</Ccy></Acct>", "<Acct/>")
        self.assertIn("MXV031", ids(xml))

    def test_mxv015_iban_validated_on_statement_account(self):
        self.assertIn("MXV016", ids(CAMT054.replace("NL91ABNA0417164300", "NL91ABNA0417164301")))

    def test_mxv032_statement_id_required(self):
        self.assertIn("MXV032", ids(CAMT053.replace("<Id>STMT-2026-12-20-001</Id>", "")))
        self.assertIn("MXV032", ids(CAMT054.replace("<Id>NTF-2026-12-20-001</Id>", "")))

    def test_mxv033_balance_type_known(self):
        self.assertIn("MXV033", ids(CAMT053.replace("<Cd>OPBD</Cd>", "<Cd>XXXX</Cd>")))

    def test_mxv034_credit_debit_indicator(self):
        self.assertIn("MXV034", ids(CAMT054.replace("<CdtDbtInd>CRDT</CdtDbtInd>", "<CdtDbtInd>PLUS</CdtDbtInd>")))

    def test_mxv035_entry_amount_positive(self):
        self.assertIn("MXV035", ids(CAMT054.replace(">5000.00<", ">-5000.00<")))

    def test_mxv036_booking_date_parseable(self):
        self.assertIn("MXV036", ids(CAMT053.replace(
            "<BookgDt><Dt>2026-12-20</Dt></BookgDt>",
            "<BookgDt><Dt>20-12-2026</Dt></BookgDt>", 1)))

    def test_mxv037_equation_with_overdraft_opening(self):
        # OPBD DBIT 100 (overdrawn) + credit 250.50 - debit 100.25
        # = +50.25 closing credit. Decimal-exact, sign-aware.
        xml = (CAMT053
               .replace(">1000.00<", ">100.00<")
               .replace("<CdtDbtInd>CRDT</CdtDbtInd>\n        <Dt><Dt>2026-12-19</Dt></Dt>",
                        "<CdtDbtInd>DBIT</CdtDbtInd>\n        <Dt><Dt>2026-12-19</Dt></Dt>")
               .replace(">1150.25<", ">50.25<"))
        self.assertNotIn("MXV037", ids(xml))
        broken = xml.replace(">50.25<", ">50.26<")
        self.assertIn("MXV037", ids(broken))

    def test_mxv037_skipped_without_balance_pair(self):
        xml = CAMT053.replace("<Cd>CLBD</Cd>", "<Cd>ITBD</Cd>")
        self.assertNotIn("MXV037", ids(xml))

    def test_mxv038_entry_count_summary(self):
        self.assertIn("MXV038", ids(CAMT053.replace(
            "<NbOfNtries>2</NbOfNtries>", "<NbOfNtries>3</NbOfNtries>")))


class TestProfiles(unittest.TestCase):
    def test_auto_detection(self):
        cases = {
            PAIN: "generic",
            PACS: "cross-border",  # UETR + SHAR charges
            load("invalid-sepa-non-eur.xml"): "sepa",
        }
        for xml, profile in cases.items():
            with self.subTest(profile=profile):
                result = validate_text(xml, now=NOW)
                self.assertEqual(result.profile, profile)
                self.assertEqual(result.profile_source, "auto")

    def test_auto_detection_sepa_instant_wins_over_sepa(self):
        xml = PAIN.replace(
            "<PmtMtd>TRF</PmtMtd>",
            "<PmtMtd>TRF</PmtMtd><PmtTpInf>"
            "<SvcLvl><Cd>SEPA</Cd></SvcLvl>"
            "<LclInstrm><Cd>INST</Cd></LclInstrm></PmtTpInf>")
        result = validate_text(xml, now=NOW)
        self.assertEqual(result.profile, "sepa-instant")
        self.assertTrue(result.valid, result.findings)

    def test_same_message_different_profile_different_verdict(self):
        # The worked example: one pacs.008, three rulebooks.
        self.assertTrue(validate_text(PACS, now=NOW).valid)
        self.assertTrue(validate_text(PACS, now=NOW, profile="cross-border").valid)
        sepa = validate_text(PACS, now=NOW, profile="sepa")
        self.assertFalse(sepa.valid)
        self.assertEqual(
            [f.rule_id for f in sepa.findings if f.severity.value == "error"],
            ["MXV040"],
        )
        self.assertIn("MXV042", [f.rule_id for f in sepa.findings])

    def test_mxv039_sepa_currency(self):
        self.assertIn("MXV039", ids(PAIN.replace('Ccy="EUR">1250.00', 'Ccy="USD">1250.00'), profile="sepa"))
        self.assertNotIn("MXV039", ids(PAIN, profile="sepa"))

    def test_mxv041_sepa_accounts_must_be_iban(self):
        xml = PAIN.replace(
            "<DbtrAcct><Id><IBAN>DE89370400440532013000</IBAN></Id></DbtrAcct>",
            "<DbtrAcct><Id><Othr><Id>ACC-123</Id></Othr></Id></DbtrAcct>")
        self.assertIn("MXV041", ids(xml, profile="sepa"))
        self.assertNotIn("MXV041", ids(xml))  # generic: other ID is fine

    def test_mxv042_sepa_service_level_warning_only(self):
        result = validate_text(PAIN, now=NOW, profile="sepa")
        self.assertEqual([f.rule_id for f in result.findings], ["MXV042"])
        self.assertTrue(result.valid)

    def test_mxv043_instant_instrument_required(self):
        self.assertIn("MXV043", ids(PAIN, profile="sepa-instant"))
        xml = PAIN.replace(
            "<PmtMtd>TRF</PmtMtd>",
            "<PmtMtd>TRF</PmtMtd><PmtTpInf><LclInstrm><Cd>INST</Cd></LclInstrm></PmtTpInf>")
        self.assertNotIn("MXV043", ids(xml, profile="sepa-instant"))

    def test_mxv044_cross_border_uetr_required(self):
        xml = PACS.replace("<UETR>3f6b2c8e-1a4d-4e5f-9b0c-1234567890ab</UETR>", "")
        self.assertIn("MXV044", ids(xml, profile="cross-border"))
        self.assertNotIn("MXV044", ids(xml, profile="generic"))

    def test_mxv045_cross_border_agent_bics_required(self):
        xml = PACS.replace(
            "<CdtrAgt><FinInstnId><BICFI>ABNANL2A</BICFI></FinInstnId></CdtrAgt>", "", 1)
        self.assertIn("MXV045", ids(xml, profile="cross-border"))

    def test_mxv046_cross_border_charges_not_slev(self):
        xml = PACS.replace("<ChrgBr>SHAR</ChrgBr>", "<ChrgBr>SLEV</ChrgBr>", 1)
        self.assertIn("MXV046", ids(xml, profile="cross-border"))
        self.assertNotIn("MXV046", ids(xml, profile="generic"))

    def test_unknown_profile_raises(self):
        with self.assertRaises(ValueError):
            validate_text(PAIN, now=NOW, profile="domestic")


class TestCliProfile(unittest.TestCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_profile_flag_changes_exit_code(self):
        code, out, _ = self.run_cli([str(S / "valid-pacs008.xml")])
        self.assertEqual(code, 0)
        self.assertIn("Profile: cross-border (auto-detected)", out)
        code, out, _ = self.run_cli(["--profile", "sepa", str(S / "valid-pacs008.xml")])
        self.assertEqual(code, 1)
        self.assertIn("Profile: sepa (explicit)", out)
        self.assertIn("[MXV040 · epc-sct-2025-v1.2]", out)

    def test_json_carries_profile_and_variant(self):
        code, out, _ = self.run_cli(
            ["--format", "json", str(S / "valid-pacs009-cov.xml")])
        self.assertEqual(code, 0)
        (entry,) = json.loads(out)["files"]
        self.assertEqual(entry["profile"], "generic")
        self.assertEqual(entry["profile_source"], "auto")
        self.assertEqual(entry["variant"], "COV")
        # backwards-compatible keys still present
        for key in ("file", "message_type", "valid", "summary", "findings"):
            self.assertIn(key, entry)


if __name__ == "__main__":
    unittest.main()
