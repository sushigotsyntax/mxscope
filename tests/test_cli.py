import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

import _bootstrap
from mx_message_validator.cli import main

S = _bootstrap.SAMPLES


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class TestCli(unittest.TestCase):
    def test_valid_file_exit_0(self):
        code, out, _ = run([str(S / "valid-pain001.xml")])
        self.assertEqual(code, 0)
        self.assertIn("VALID (pain.001.001.09)", out)

    def test_invalid_file_exit_1(self):
        code, out, _ = run([str(S / "invalid-ctrl-sum.xml")])
        self.assertEqual(code, 1)
        self.assertIn("[MXV008]", out)
        self.assertIn("Fix:", out)

    def test_missing_file_exit_2(self):
        code, _, err = run([str(S / "does-not-exist.xml")])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_oversized_file_exit_2(self):
        code, _, err = run(["--max-bytes", "10", str(S / "valid-pain001.xml")])
        self.assertEqual(code, 2)
        self.assertIn("limit is 10 bytes", err)

    def test_json_output_shape(self):
        code, out, _ = run(
            ["--format", "json", str(S / "invalid-duplicate-end-to-end.xml")]
        )
        self.assertEqual(code, 1)
        payload = json.loads(out)
        (entry,) = payload["files"]
        self.assertEqual(entry["message_type"], "pain.001.001.09")
        self.assertFalse(entry["valid"])
        self.assertEqual(entry["summary"], {"errors": 1, "warnings": 0})
        (finding,) = entry["findings"]
        self.assertEqual(
            set(finding),
            {"rule_id", "severity", "location", "message", "remediation", "source"},
        )
        self.assertEqual(finding["rule_id"], "MXV021")
        self.assertEqual(finding["severity"], "error")
        self.assertIn("CdtTrfTxInf[2]", finding["location"])

    def test_multiple_files_worst_exit_wins(self):
        code, out, _ = run(
            [str(S / "valid-pacs008.xml"), str(S / "invalid-iban-checksum.xml")]
        )
        self.assertEqual(code, 1)
        self.assertIn("VALID", out)
        self.assertIn("INVALID", out)

    def test_verbose_emits_json_logs_to_stderr(self):
        code, _, err = run(["--verbose", str(S / "valid-pacs008.xml")])
        self.assertEqual(code, 0)
        record = json.loads(err.strip().splitlines()[-1])
        self.assertEqual(record["event"], "validation_completed")
        self.assertEqual(record["message_type"], "pacs.008.001.08")
        self.assertIn("run_id", record)


if __name__ == "__main__":
    unittest.main()
