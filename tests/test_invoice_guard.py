import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import invoice_guard as guard

ROOT = Path(__file__).resolve().parents[1]
UBL = (ROOT / "examples/ubl-invoice.xml").read_text()
CII = (ROOT / "examples/cii-invoice.xml").read_text()


class InvoiceGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, text):
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, *args):
        process = subprocess.run(
            [sys.executable, str(ROOT / "invoice_guard.py"), *map(str, args)],
            capture_output=True, text=True, check=False,
        )
        return process.returncode, json.loads(process.stdout)

    def test_extract_ubl(self):
        record = guard.inspect(self.write("test.xml", UBL))
        self.assertEqual(record["status"], "clean")
        self.assertEqual(record["invoice_id"], "DEMO-2026-001")
        self.assertEqual(record["seller_key"], "vat:DE000000000")
        self.assertEqual(record["payable_amount"], "119.00")

    def test_extract_cii(self):
        record = guard.inspect(self.write("test.xml", CII))
        self.assertEqual((record["status"], record["syntax"], record["issue_date"]),
                         ("clean", "CII", "2026-12-01"))

    def test_cross_syntax_duplicate_in_both_records(self):
        self.write("ubl.xml", UBL)
        self.write("cii.xml", CII)
        code, result = self.cli(self.path)
        self.assertEqual(code, 1)
        self.assertEqual(result["summary"]["review"], 2)
        for record in result["records"]:
            self.assertIn("possible_duplicate_invoice", record["issues"])
            self.assertNotIn("duplicate_bytes", record["issues"])

    def test_exact_duplicate(self):
        self.write("a.xml", UBL)
        self.write("b.xml", UBL)
        code, report = self.cli(self.path)
        self.assertEqual(code, 1)
        self.assertTrue(all("duplicate_bytes" in r["issues"] for r in report["records"]))

    def test_distinct_supplier_same_number(self):
        self.write("a.xml", UBL)
        self.write("b.xml", UBL.replace("DE000000000", "DE000000001"))
        code, report = self.cli(self.path)
        self.assertEqual(code, 0)
        self.assertEqual(report["summary"]["clean"], 2)

    def test_bad_values(self):
        path = self.write("bad.xml", UBL.replace("2026-12-01", "2026-02-31")
                          .replace("119.00", "NaN").replace('currencyID="EUR"', 'currencyID="USD"'))
        record = guard.inspect(path)
        self.assertEqual(record["status"], "review")
        self.assertIn("invalid_issue_date", record["issues"])
        self.assertIn("invalid_payable_amount", record["issues"])
        self.assertIn("payable_currency_mismatch", record["issues"])

    def test_missing_fields(self):
        record = guard.inspect(self.write("missing.xml", '<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"/>'))
        self.assertIn("missing_seller_name", record["issues"])
        self.assertIn("missing_payable_amount", record["issues"])

    def test_dtd_is_rejected(self):
        record = guard.inspect(self.write("unsafe.xml", '<!DOCTYPE x [<!ENTITY e "secret">]><x>&e;</x>'))
        self.assertEqual(record["status"], "error")
        self.assertIn("forbidden_xml_declaration", record["issues"])

    def test_wrong_namespace_rejected(self):
        record = guard.inspect(self.write("wrong.xml", '<Invoice xmlns="urn:unrelated"/>'))
        self.assertIn("unsupported_root", record["issues"])

    def test_malformed_xml(self):
        self.write("bad.xml", "<bad>")
        code, report = self.cli(self.path)
        self.assertEqual(code, 2)
        self.assertIn("invalid_xml", report["records"][0]["issues"])

    def test_size_bound(self):
        path = self.path / "huge.xml"
        path.write_bytes(b"x" * (guard.MAX_BYTES + 1))
        self.assertIn("file_too_large", guard.inspect(path)["issues"])

    def test_recursive_and_redact(self):
        self.write("nested/invoice.xml", UBL)
        empty_code, _ = self.cli(self.path)
        self.assertEqual(empty_code, 2)
        code, report = self.cli(self.path, "--recursive", "--redact")
        self.assertEqual(code, 0)
        record = report["records"][0]
        self.assertNotIn("file", record)
        self.assertNotIn("sha256", record)
        self.assertNotIn("invoice_id", record)

    def test_utf16_rejected(self):
        path = self.path / "utf16.xml"
        path.write_bytes(UBL.encode("utf-16"))
        self.assertIn("unsupported_encoding", guard.inspect(path)["issues"])

    def test_ubl_credit_note_not_invoice_duplicate(self):
        credit = (UBL.replace("Invoice-2", "CreditNote-2")
                  .replace("<Invoice ", "<CreditNote ").replace("</Invoice>", "</CreditNote>")
                  .replace("InvoiceTypeCode", "CreditNoteTypeCode").replace(">380<", ">381<"))
        self.write("invoice.xml", UBL)
        self.write("credit.xml", credit)
        code, report = self.cli(self.path)
        self.assertEqual(code, 0)
        self.assertEqual(report["summary"]["clean"], 2)


if __name__ == "__main__":
    unittest.main()
