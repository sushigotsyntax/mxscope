"""Large-message performance regression tests.

Location building used to rescan a parent's children for every field
extracted, making validation quadratic in the number of transactions
sharing a parent (4,000 transactions took ~45 s).  The locator now
precomputes each element's path segment in one pass; these tests pin
both the timing (generous threshold, not a benchmark) and the exact
location strings at scale, so the optimisation cannot change output.
"""

import time
import unittest
from datetime import datetime, timezone

import _bootstrap  # noqa: F401  (puts src/ on sys.path)
from mx_message_validator import validate_bytes

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def pain001(n: int, *, duplicate_last: bool = False,
            drop_last_creditor_name: bool = False,
            bad_last_iban: bool = False) -> bytes:
    txs = []
    for i in range(n):
        end_to_end = "INV-0" if (duplicate_last and i == n - 1) else f"INV-{i}"
        creditor_name = (
            "" if (drop_last_creditor_name and i == n - 1)
            else "<Nm>Jonas Weber</Nm>"
        )
        creditor_iban = (
            "NL91ABNA0417164301" if (bad_last_iban and i == n - 1)
            else "NL91ABNA0417164300"
        )
        txs.append(
            "<CdtTrfTxInf>"
            f"<PmtId><EndToEndId>{end_to_end}</EndToEndId></PmtId>"
            '<Amt><InstdAmt Ccy="EUR">10.00</InstdAmt></Amt>'
            "<CdtrAgt><FinInstnId><BICFI>ABNANL2A</BICFI></FinInstnId></CdtrAgt>"
            f"<Cdtr>{creditor_name}</Cdtr>"
            f"<CdtrAcct><Id><IBAN>{creditor_iban}</IBAN></Id></CdtrAcct>"
            f"<RmtInf><Ustrd>Invoice {i}</Ustrd></RmtInf>"
            "</CdtTrfTxInf>"
        )
    return (
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.001.09">'
        "<CstmrCdtTrfInitn>"
        "<GrpHdr><MsgId>MSG-LARGE</MsgId>"
        "<CreDtTm>2026-12-20T09:30:00+01:00</CreDtTm>"
        f"<NbOfTxs>{n}</NbOfTxs><CtrlSum>{n * 10}.00</CtrlSum></GrpHdr>"
        "<PmtInf><PmtInfId>PMT-LARGE</PmtInfId><PmtMtd>TRF</PmtMtd>"
        "<ReqdExctnDt><Dt>2027-01-15</Dt></ReqdExctnDt>"
        "<Dbtr><Nm>Mira Kapoor</Nm></Dbtr>"
        "<DbtrAcct><Id><IBAN>DE89370400440532013000</IBAN></Id></DbtrAcct>"
        "<DbtrAgt><FinInstnId><BICFI>DEUTDEFF</BICFI></FinInstnId></DbtrAgt>"
        "<ChrgBr>SLEV</ChrgBr>"
        + "".join(txs)
        + "</PmtInf></CstmrCdtTrfInitn></Document>"
    ).encode()


class TestLargeMessages(unittest.TestCase):
    def test_large_message_validates_quickly(self):
        # 4,000 transactions (~1.3 MB): ~45 s before the locator fix,
        # well under a second after.  10 s is deliberately generous so
        # slow CI machines do not flake, while a quadratic regression
        # still fails by a wide margin.
        data = pain001(4000)
        start = time.perf_counter()
        result = validate_bytes(data, now=NOW)
        elapsed = time.perf_counter() - start
        self.assertEqual(result.findings, [])
        self.assertLess(elapsed, 10.0)

    def test_sibling_index_in_location_at_scale(self):
        result = validate_bytes(pain001(3000, duplicate_last=True), now=NOW)
        duplicates = [f for f in result.findings if f.rule_id == "MXV021"]
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(
            duplicates[0].location,
            "/Document/CstmrCdtTrfInitn/PmtInf/CdtTrfTxInf[3000]"
            "/PmtId/EndToEndId",
        )

    def test_bad_iban_location_at_scale(self):
        result = validate_bytes(pain001(50, bad_last_iban=True), now=NOW)
        bad = [f for f in result.findings if f.rule_id == "MXV016"]
        self.assertEqual(len(bad), 1)
        self.assertEqual(
            bad[0].location,
            "/Document/CstmrCdtTrfInitn/PmtInf/CdtTrfTxInf[50]"
            "/CdtrAcct/Id/IBAN",
        )

    def test_missing_element_keeps_generic_fallback_location(self):
        # Pre-existing behaviour, preserved by the optimisation: a
        # missing element has no node to locate, so the finding uses
        # the extractor's generic fallback path (no sibling index).
        result = validate_bytes(
            pain001(50, drop_last_creditor_name=True), now=NOW
        )
        missing = [f for f in result.findings if f.rule_id == "MXV014"]
        self.assertEqual(len(missing), 1)
        self.assertEqual(
            missing[0].location,
            "/Document/CstmrCdtTrfInitn/PmtInf/CdtTrfTxInf/Cdtr/Nm",
        )

    def test_single_transaction_location_has_no_index(self):
        # A lone sibling keeps its bare name (no "[1]"), as before.
        result = validate_bytes(
            pain001(1, drop_last_creditor_name=True), now=NOW
        )
        missing = [f for f in result.findings if f.rule_id == "MXV014"]
        self.assertEqual(len(missing), 1)
        self.assertIn("CdtTrfTxInf/Cdtr/Nm", missing[0].location)
        self.assertNotIn("[1]", missing[0].location)


if __name__ == "__main__":
    unittest.main()
