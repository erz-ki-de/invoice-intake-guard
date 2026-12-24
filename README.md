# Invoice Intake Guard

**Local-first e-invoice intake checks for small businesses and open accounting workflows.**

Invoice Intake Guard is an early-stage, dependency-free Python command-line tool that reads structured UBL and CII XML invoices on your own machine, extracts selected header metadata, flags files for manual review and identifies possible invoice duplicates across formats. No account, external API, cloud upload or LLM is required.

[Deutsch](#deutsch) · [Usage](#usage) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)

## Why this exists

Small businesses receiving e-invoices often need a lightweight intake step before handing documents to accounting software or a full standards validator. The same invoice may arrive twice: once as a UBL document and again in a different representation. A simple file hash will not catch that case.

This project is intended to give people and automation tools a transparent, local review signal without changing or transmitting the originals. It is developed as an independent ERZ-KI project.

## Usage

Requires Python 3.9 or newer. No packages to install.

```bash
python3 invoice_guard.py incoming/
python3 invoice_guard.py incoming/ --recursive
python3 invoice_guard.py invoice.xml --redact
python3 invoice_guard.py examples/ --redact
```

The included **synthetic** fixtures contain the same fictional invoice represented in two XML syntaxes. They are intentionally minimal, not schema-valid invoices. The last command reports both as potential duplicates and exits with status 1.

```json
{
  "version": "0.1.0",
  "summary": {
    "clean": 0,
    "review": 2,
    "error": 0
  },
  "records": [
    {
      "record": 1,
      "syntax": "CII",
      "document_kind": "invoice",
      "issues": ["possible_duplicate_invoice"],
      "status": "review"
    },
    {
      "record": 2,
      "syntax": "UBL",
      "document_kind": "invoice",
      "issues": ["possible_duplicate_invoice"],
      "status": "review"
    }
  ]
}
```

### What is checked?

| Check | Behavior |
|---|---|
| Document format | Recognizes UBL Invoice, UBL CreditNote and CII root namespaces. |
| Header metadata | Extracts invoice number, issue date, document type, seller name/identifier, currency and payable amount from known locations. |
| Basic review signals | Flags selected absent fields, invalid date/amount shapes, UBL amount-currency mismatch and unsupported/unknown document types. |
| Exact duplicates | Marks every member of groups with the same SHA-256 digest. |
| Possible business duplicates | Groups by seller VAT ID or qualified legal identifier, document kind and invoice number; the grouping can span UBL and CII. |
| Local handling | Reads files only; emits JSON to stdout. DTD/entity declarations, unsupported encodings and inputs above 5 MiB are rejected. |

A possible duplicate is **not proof** of an erroneous invoice. Corrections, reused numbering schemes, unrecognized seller identifiers and data quality can cause false positives or negatives. Bare identifiers, names, file names and amounts are not used as substitutes for seller identity. If the necessary IDs are absent, matching is limited and the tool reports that fact.

Exit codes:

- **0:** no implemented review signal or input error.
- **1:** at least one item needs manual review.
- **2:** input or parsing error; review all records, even if some were parsed successfully.

Directories include regular XML files (case insensitive); subdirectories require `--recursive`. Symlinked files and symlinked descendants are skipped. Explicit non-XML files return a parsing/format error if they are not recognized XML. Everything is assessed within a single invocation; no database or history is created.

## Privacy and limitations

Default JSON includes source paths, seller information, invoice numbers, dates, currency, payable amounts and file digests. It may contain confidential data. Keep reports private and do not commit real invoices. Use `--redact` for aggregate issue reports (which still reveal format and review status). This is not a guarantee of anonymity. The program itself neither uploads data nor moves files.

**This is an intake aid, not an EN 16931/XRechnung/Peppol conformance, tax, fraud, signature or legal validator.** It does not check all required fields, line items, arithmetic, authenticity, supplier identity, payment accounts, ISO currency membership, tax identifiers, or whether payment is authorized. It does not open PDF containers, extract embedded ZUGFeRD/Factur-X XML, handle OCR or accept UTF-16. A status of `clean` means only that the currently implemented checks did not flag the file. Always use an appropriate official validator and your own accounting controls before approval or payment.

Recommended reference resources:

- [XRechnung / KoSIT official project](https://xeinkauf.de/xrechnung)
- [KoSIT FAQ on XRechnung and validator configuration](https://xeinkauf.de/xrechnung/faq/)
- [Peppol BIS Billing UBL invoice syntax](https://docs.peppol.eu/poacc/billing/3.0/syntax/ubl-invoice/)

The code is a deliberately small, independent implementation, not endorsed by any of these projects.

## Development

```bash
python3 -m unittest discover -s tests -v
```

The tests cover extraction, cross-syntax and exact duplicates, review conditions, different sellers, credit-note separation, rejected encodings and DTDs, size limit, redacted output and CLI exit codes.

This is a new project (v0.1.0); production adoption, compliance and security auditing have not been established. Please send reproducible improvements using fictional data and see [CONTRIBUTING.md](CONTRIBUTING.md).

### Roadmap

- Add more synthetic fixtures and supported CII document types with tests.
- Compare extraction against current public official reference fixtures where their licenses permit.
- Add an optional local integration with an installed standards validator (no bundled standards or silent downloads).
- Explore a persistent duplicate manifest that stores only needed identifiers, with explicit retention and privacy controls.
- Improve sandboxing and resource limits for batch handling.

These are proposed enhancements, not existing features or commitments.

---

## Deutsch

**Invoice Intake Guard – lokale Vorprüfung für E-Rechnungen.**

Das Projekt hilft kleinen Unternehmen und technischen Integratoren dabei, XML-Rechnungen vor der Übergabe an die Buchhaltung zu sichten. Es läuft direkt mit Python, ohne Cloud, ohne KI-Anbieter und ohne zusätzliche Python-Pakete.

- UBL-Rechnungen, UBL-Gutschriften und CII-Rechnungsdaten erkennen
- Rechnungsnummer, Datum, Aussteller, Währung und Zahlbetrag auslesen
- Auffällige oder fehlende Angaben zur manuellen Prüfung markieren
- Bytegleiche Dateien sowie mögliche Dubletten zwischen Formaten erkennen
- JSON-Ausgabe für eigene Workflow-Integrationen; optional mit `--redact` ohne die direkten Rechnungsdaten

**Beispiel:** `python3 invoice_guard.py examples/ --redact` meldet zwei mögliche Dubletten. Die Beispieldateien sind frei erfunden und absichtlich minimal, keine gültigen Rechnungen.

**Hinweis:** Das Werkzeug ersetzt weder die fachliche Prüfung noch einen offiziellen Validator oder die Buchhaltung. Es verändert keine Rechnungen, erteilt keine Zahlungsfreigaben und ist keine Konformitätsbescheinigung. Eine unauffällige Datei ist nicht automatisch fehlerfrei. Geschäfts- und personenbezogene Inhalte gehören niemals in öffentliche Issues oder Pull Requests.

Aktueller Entwicklungsstand: v0.1.0. Beiträge und Tests mit synthetischen Beispielen sind willkommen.
