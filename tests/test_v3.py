"""v3: rulebook provenance, postal addresses, CBPR+ tightening."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone

import _bootstrap
from mx_message_validator import RULEBOOKS, __version__, validate_bytes, validate_text
from mx_message_validator.cli import main
from mx_message_validator.rules import RULES
from mx_message_validator.validator import PostalAddress, Field

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
S = _bootstrap.SAMPLES


def load(name: str) -> str:
    return (S / name).read_text(encoding="utf-8")


def ids(xml: str, **kwargs) -> list[str]:
    return [f.rule_id for f in validate_text(xml, now=NOW, **kwargs).findings]


PACS = load("valid-pacs008.xml")
HYBRID = load("valid-pacs008-hybrid-address.xml")
UNSTRUCTURED = load("warning-unstructured-address.xml")
PAIN = load("valid-pain001.xml")


def with_creditor_address(address_xml: str) -> str:
    return PACS.replace(
        "<Cdtr><Nm>Jonas Weber</Nm></Cdtr>",
        f"<Cdtr><Nm>Jonas Weber</Nm><PstlAdr>{address_xml}</PstlAdr></Cdtr>",
    )


class TestAddressClassification(unittest.TestCase):
    def form(self, **kwargs):
        defaults = dict(
            location="/x", town=Field(None, "/x/TwnNm"),
            country=Field(None, "/x/Ctry"), address_lines=[],
            has_structured_elements=False,
        )
        defaults.update(kwargs)
        return PostalAddress(**defaults).form

    def test_forms(self):
        line = [Field("Street 1", "/x/AdrLine")]
        self.assertEqual(self.form(
            town=Field("Berlin", "/x"), country=Field("DE", "/x")), "structured")
        self.assertEqual(self.form(
            town=Field("Berlin", "/x"), country=Field("DE", "/x"),
            address_lines=line), "hybrid")
        self.assertEqual(self.form(address_lines=line), "unstructured")
        self.assertEqual(self.form(has_structured_elements=True), "structured")
        self.assertEqual(self.form(), "empty")

    def test_hybrid_and_structured_sample_is_clean(self):
        result = validate_bytes(
            (S / "valid-pacs008-hybrid-address.xml").read_bytes(), now=NOW)
        self.assertTrue(result.valid, result.findings)
        self.assertEqual(result.findings, [])


class TestAddressRules(unittest.TestCase):
    def test_mxv047_missing_town_or_country(self):
        xml = with_creditor_address("<Ctry>NL</Ctry><AdrLine>Herengracht 420</AdrLine>")
        self.assertIn("MXV047", ids(xml))
        xml = with_creditor_address("<TwnNm>Amsterdam</TwnNm>")
        self.assertIn("MXV047", ids(xml))
        xml = with_creditor_address("<StrtNm>Herengracht</StrtNm>")
        self.assertIn("MXV047", ids(xml))

    def test_mxv047_not_for_unstructured(self):
        self.assertNotIn("MXV047", ids(UNSTRUCTURED))

    def test_mxv048_country_format(self):
        for bad in ("NLD", "nl", "Netherlands", "N1"):
            xml = with_creditor_address(
                f"<TwnNm>Amsterdam</TwnNm><Ctry>{bad}</Ctry>")
            self.assertIn("MXV048", ids(xml), bad)
        xml = with_creditor_address("<TwnNm>Amsterdam</TwnNm><Ctry>NL</Ctry>")
        self.assertNotIn("MXV048", ids(xml))

    def test_mxv049_hybrid_line_limits(self):
        three = with_creditor_address(
            "<TwnNm>Amsterdam</TwnNm><Ctry>NL</Ctry>"
            "<AdrLine>a</AdrLine><AdrLine>b</AdrLine><AdrLine>c</AdrLine>")
        self.assertIn("MXV049", ids(three))
        long_line = with_creditor_address(
            "<TwnNm>Amsterdam</TwnNm><Ctry>NL</Ctry>"
            f"<AdrLine>{'x' * 71}</AdrLine>")
        self.assertIn("MXV049", ids(long_line))
        at_limit = with_creditor_address(
            "<TwnNm>Amsterdam</TwnNm><Ctry>NL</Ctry>"
            f"<AdrLine>{'x' * 70}</AdrLine><AdrLine>y</AdrLine>")
        self.assertNotIn("MXV049", ids(at_limit))

    def test_mxv050_unstructured_warning_per_profile(self):
        result = validate_text(UNSTRUCTURED, now=NOW)  # auto cross-border
        self.assertTrue(result.valid)  # warning only: removal deferred
        self.assertEqual([f.rule_id for f in result.findings], ["MXV050"])
        self.assertIn("MXV050", ids(UNSTRUCTURED, profile="sepa"))
        self.assertIn("MXV050", ids(UNSTRUCTURED, profile="sepa-instant"))
        self.assertNotIn("MXV050", ids(UNSTRUCTURED, profile="generic"))

    def test_mxv051_town_duplicated_in_line(self):
        xml = with_creditor_address(
            "<TwnNm>Amsterdam</TwnNm><Ctry>NL</Ctry>"
            "<AdrLine>Herengracht 420, Amsterdam</AdrLine>")
        self.assertIn("MXV051", ids(xml))
        self.assertNotIn("MXV051", ids(HYBRID))


class TestCbprTightening(unittest.TestCase):
    def test_mxv052_one_transaction_cross_border(self):
        two = PACS.replace("<NbOfTxs>1</NbOfTxs>", "<NbOfTxs>2</NbOfTxs>")
        tx_start = two.index("    <CdtTrfTxInf>")
        tx_end = two.index("</CdtTrfTxInf>") + len("</CdtTrfTxInf>")
        tx = two[tx_start:tx_end].replace("ORDER-7001", "ORDER-7002").replace(
            "3f6b2c8e-1a4d-4e5f-9b0c-1234567890ab",
            "8a1d4f20-6c3b-4a7e-8d9f-abcdef012345")
        two = two[:tx_end] + "\n" + tx + two[tx_end:]
        self.assertIn("MXV052", ids(two, profile="cross-border"))
        self.assertNotIn("MXV052", ids(two, profile="generic"))
        self.assertNotIn("MXV052", ids(PACS, profile="cross-border"))

    def test_mxv053_uetr_lowercase_uuidv4(self):
        upper = PACS.replace(
            "3f6b2c8e-1a4d-4e5f-9b0c-1234567890ab",
            "3F6B2C8E-1A4D-4E5F-9B0C-1234567890AB")
        self.assertEqual(ids(upper, profile="cross-border"), ["MXV053"])
        v1 = PACS.replace(
            "3f6b2c8e-1a4d-4e5f-9b0c-1234567890ab",
            "3f6b2c8e-1a4d-1e5f-9b0c-1234567890ab")
        self.assertIn("MXV053", ids(v1, profile="cross-border"))
        self.assertNotIn("MXV053", ids(upper, profile="generic"))
        self.assertNotIn("MXV053", ids(PACS, profile="cross-border"))


class TestProvenance(unittest.TestCase):
    def test_every_rule_source_is_registered(self):
        for rule in RULES:
            with self.subTest(rule=rule.rule_id):
                self.assertIn(rule.source, RULEBOOKS)

    def test_registry_entries_complete(self):
        for rulebook in RULEBOOKS.values():
            for value in (rulebook.name, rulebook.publisher,
                          rulebook.version, rulebook.effective,
                          rulebook.status, rulebook.scope):
                self.assertTrue(value.strip(), rulebook.rulebook_id)

    def test_validated_against_per_profile(self):
        result = validate_text(PACS, now=NOW)
        self.assertEqual(result.profile, "cross-border")
        joined = " · ".join(result.validated_against)
        self.assertIn("ISO 20022 pacs.008.001.08", joined)
        self.assertIn("SWIFT CBPR+ (swift.cbprplus.03)", joined)
        self.assertIn(f"MXscope rules v{__version__}", joined)
        self.assertEqual(result.mxscope_version, __version__)
        self.assertIn("swift-cbpr-plus",
                      [rb["rulebook_id"] for rb in result.rulebooks])

        generic = validate_text(PAIN, now=NOW, profile="generic")
        self.assertIn("no scheme rulebook",
                      " · ".join(generic.validated_against))

        sepa = validate_text(PAIN, now=NOW, profile="sepa")
        self.assertIn("EPC 2025 SCT / SDD Core Rulebooks v1.2",
                      " · ".join(sepa.validated_against))

    def test_finding_carries_source(self):
        result = validate_text(UNSTRUCTURED, now=NOW)
        (finding,) = result.findings
        self.assertEqual(finding.source, "epc-address-guidance")
        self.assertEqual(finding.to_dict()["source"], "epc-address-guidance")

    def test_cli_text_and_json_provenance(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(S / "valid-pacs008.xml")])
        self.assertEqual(code, 0)
        self.assertIn(
            "Validated against: ISO 20022 pacs.008.001.08 · "
            "SWIFT CBPR+ (swift.cbprplus.03)", out.getvalue())

        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--format", "json",
                         str(S / "warning-unstructured-address.xml")])
        self.assertEqual(code, 0)  # warning only
        (entry,) = json.loads(out.getvalue())["files"]
        self.assertTrue(entry["validated_against"])
        self.assertEqual(entry["mxscope_version"], __version__)
        self.assertEqual(entry["findings"][0]["source"],
                         "epc-address-guidance")


if __name__ == "__main__":
    unittest.main()
