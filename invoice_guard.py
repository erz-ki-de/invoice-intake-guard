#!/usr/bin/env python3
"""Local XML invoice intake triage, not a standards validator."""

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

VERSION = "0.1.0"
MAX_BYTES = 5 * 1024 * 1024
NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}
UBL_INVOICE = "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice"
UBL_CREDIT = "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote"
CII = "{" + NS["rsm"] + "}CrossIndustryInvoice"


def node(element, path):
    return element.find(path, NS) if element is not None else None


def val(element, path):
    found = node(element, path)
    return (found.text or "").strip() if found is not None else ""


def first(*items):
    return next((v for v in items if v), "")


def normalized_vat(value):
    return "".join(value.upper().split())


def identifier(element):
    if element is None or not (element.text or "").strip():
        return ""
    scheme = element.get("schemeID", "").strip()
    return f"{scheme}:{element.text.strip()}" if scheme else ""


def base_record(path):
    return {
        "file": str(path),
        "sha256": "",
        "syntax": "",
        "document_kind": "",
        "document_type_code": "",
        "invoice_id": "",
        "issue_date": "",
        "seller_name": "",
        "seller_key": "",
        "currency": "",
        "payable_amount": "",
        "issues": [],
        "status": "clean",
    }


def extract_ubl(root, record):
    record["syntax"] = "UBL"
    record["document_kind"] = "credit_note" if root.tag == UBL_CREDIT else "invoice"
    type_path = "cbc:CreditNoteTypeCode" if root.tag == UBL_CREDIT else "cbc:InvoiceTypeCode"
    record["document_type_code"] = val(root, type_path)
    party = node(root, "cac:AccountingSupplierParty/cac:Party")
    record["seller_name"] = first(
        val(party, "cac:PartyLegalEntity/cbc:RegistrationName"),
        val(party, "cac:PartyName/cbc:Name"),
    )
    if party is not None:
        for tax in party.findall("cac:PartyTaxScheme", NS):
            if val(tax, "cac:TaxScheme/cbc:ID").upper() == "VAT":
                vat = normalized_vat(val(tax, "cbc:CompanyID"))
                if vat:
                    record["seller_key"] = "vat:" + vat
                    break
        if not record["seller_key"]:
            for legal in party.findall("cac:PartyLegalEntity", NS):
                key = identifier(node(legal, "cbc:CompanyID"))
                if key:
                    record["seller_key"] = "legal:" + key
                    break
    record["invoice_id"] = val(root, "cbc:ID")
    record["issue_date"] = val(root, "cbc:IssueDate")
    record["currency"] = val(root, "cbc:DocumentCurrencyCode")
    amount = node(root, "cac:LegalMonetaryTotal/cbc:PayableAmount")
    record["payable_amount"] = val(root, "cac:LegalMonetaryTotal/cbc:PayableAmount")
    if amount is not None and amount.get("currencyID") and record["currency"]:
        if amount.get("currencyID") != record["currency"]:
            issue(record, "payable_currency_mismatch")


def extract_cii(root, record):
    record["syntax"] = "CII"
    doc = node(root, "rsm:ExchangedDocument")
    transaction = node(root, "rsm:SupplyChainTradeTransaction")
    agreement = node(transaction, "ram:ApplicableHeaderTradeAgreement")
    settlement = node(transaction, "ram:ApplicableHeaderTradeSettlement")
    party = node(agreement, "ram:SellerTradeParty")
    record["invoice_id"] = val(doc, "ram:ID")
    type_code = val(doc, "ram:TypeCode")
    record["document_type_code"] = type_code
    record["document_kind"] = (
        "credit_note" if type_code == "381" else "invoice" if type_code == "380"
        else "unknown"
    )
    raw_date = node(doc, "ram:IssueDateTime/udt:DateTimeString")
    if raw_date is not None:
        raw = (raw_date.text or "").strip()
        if raw_date.get("format") == "102" and re.fullmatch(r"[0-9]{8}", raw):
            record["issue_date"] = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        elif raw:
            issue(record, "unsupported_issue_date_format")
    record["seller_name"] = val(party, "ram:Name")
    if party is not None:
        for tax in party.findall("ram:SpecifiedTaxRegistration", NS):
            id_node = node(tax, "ram:ID")
            if id_node is not None and id_node.get("schemeID") == "VA":
                vat = normalized_vat(id_node.text or "")
                if vat:
                    record["seller_key"] = "vat:" + vat
                    break
        if not record["seller_key"]:
            legal = identifier(node(party, "ram:SpecifiedLegalOrganization/ram:ID"))
            if legal:
                record["seller_key"] = "legal:" + legal
    record["currency"] = val(settlement, "ram:InvoiceCurrencyCode")
    record["payable_amount"] = val(
        settlement, "ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:DuePayableAmount"
    )


def issue(record, code, error=False):
    if code not in record["issues"]:
        record["issues"].append(code)
    if error:
        record["status"] = "error"
    elif record["status"] != "error":
        record["status"] = "review"


def inspect(path):
    result = base_record(path)
    try:
        # Bounded reads, no XML DTD/entity declarations, no regular file mutation.
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except OSError:
        issue(result, "read_failed", True)
        return result
    if len(raw) > MAX_BYTES:
        issue(result, "file_too_large", True)
        return result
    result["sha256"] = hashlib.sha256(raw).hexdigest()
    try:
        xml = raw.decode("utf-8-sig")
    except UnicodeError:
        issue(result, "unsupported_encoding", True)
        return result
    if "\x00" in xml or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", xml, re.IGNORECASE):
        issue(result, "forbidden_xml_declaration", True)
        return result
    encoding = re.match(r'^<\?xml[^?]*encoding\s*=\s*[\'"]([^\'"]+)', xml, re.IGNORECASE)
    if encoding and encoding.group(1).lower() not in ("utf-8", "utf8", "us-ascii", "ascii"):
        issue(result, "unsupported_encoding", True)
        return result
    try:
        root = ET.fromstring(xml)
    except (ET.ParseError, ValueError):
        issue(result, "invalid_xml", True)
        return result
    if root.tag in (UBL_INVOICE, UBL_CREDIT):
        extract_ubl(root, result)
    elif root.tag == CII:
        extract_cii(root, result)
    else:
        issue(result, "unsupported_root", True)
        return result
    for field in ("invoice_id", "issue_date", "seller_name", "currency", "payable_amount"):
        if not result[field]:
            issue(result, "missing_" + field)
    if not result["seller_key"]:
        issue(result, "seller_identifier_missing_duplicate_check_limited")
    if result["document_kind"] == "unknown" or not result["document_type_code"]:
        issue(result, "document_type_unclassified")
    if result["issue_date"]:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", result["issue_date"]):
                raise ValueError
            date.fromisoformat(result["issue_date"])
        except ValueError:
            issue(result, "invalid_issue_date")
    if result["currency"] and not re.fullmatch(r"[A-Z]{3}", result["currency"]):
        issue(result, "invalid_currency_shape")
    if result["payable_amount"] and not re.fullmatch(
        r"[+-]?[0-9]+(?:\.[0-9]+)?", result["payable_amount"]
    ):
        issue(result, "invalid_payable_amount")
    return result


def group_duplicates(records):
    """Mark each member of each possible duplicate cluster, not just later files."""
    hashes, business = {}, {}
    for idx, record in enumerate(records):
        if record["sha256"]:
            hashes.setdefault(record["sha256"], []).append(idx)
        if record["status"] != "error" and record["invoice_id"] and record["seller_key"]:
            if record["document_kind"] in ("invoice", "credit_note"):
                key = (
                    record["seller_key"], record["document_kind"], record["invoice_id"]
                )
                business.setdefault(key, []).append(idx)
    for code, groups in (("duplicate_bytes", hashes), ("possible_duplicate_invoice", business)):
        for members in groups.values():
            if len(members) > 1:
                for idx in members:
                    issue(records[idx], code)


def iter_inputs(paths, recursive):
    """Directories include XML files only; explicit files get inspected as given."""
    files, bad = set(), []
    for value in paths:
        path = Path(value)
        if path.is_symlink():
            bad.append((path, "symlink_skipped"))
        elif path.is_file():
            files.add(path.absolute())
        elif path.is_dir():
            try:
                iterator = path.rglob("*") if recursive else path.iterdir()
                for item in iterator:
                    if item.suffix.lower() == ".xml" and item.is_file() and not item.is_symlink():
                        # Avoid following symlinked descendants; pathlib traversal behavior
                        # differs by runtime.
                        relative_parts = item.relative_to(path).parts[:-1]
                        if any(path.joinpath(*relative_parts[:n]).is_symlink()
                               for n in range(1, len(relative_parts) + 1)):
                            continue
                        files.add(item.absolute())
            except OSError:
                bad.append((path, "directory_read_failed"))
        else:
            bad.append((path, "input_not_found_or_not_regular"))
    return sorted(files, key=str), bad


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", help="XML files or directories")
    parser.add_argument("--recursive", action="store_true", help="include subdirectories")
    parser.add_argument(
        "--redact", action="store_true",
        help="omit file names, hashes, identifiers, names, dates, currency and amounts",
    )
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    paths, bad = iter_inputs(args.paths, args.recursive)
    records = [inspect(path) for path in paths]
    for path, code in bad:
        record = base_record(path)
        issue(record, code, True)
        records.append(record)
    if not records:
        print(json.dumps({"version": VERSION, "records": [], "error": "no_xml_inputs"}))
        return 2
    group_duplicates(records)
    counts = {state: sum(r["status"] == state for r in records)
              for state in ("clean", "review", "error")}
    if args.redact:
        records = [
            {"record": idx, "syntax": r["syntax"], "document_kind": r["document_kind"],
             "issues": r["issues"], "status": r["status"]}
            for idx, r in enumerate(records, 1)
        ]
    print(json.dumps({"version": VERSION, "summary": counts, "records": records},
                     ensure_ascii=False, indent=2))
    return 2 if counts["error"] else 1 if counts["review"] else 0


if __name__ == "__main__":
    sys.exit(run())
