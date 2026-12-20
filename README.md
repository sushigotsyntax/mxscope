# MXscope — ISO 20022 message validator

MXscope is a business-rule validator for ISO 20022 (MX) payment messages —
`pain.001` customer credit transfer initiation and `pacs.008`
FI-to-FI customer credit transfer — written in dependency-free Python.

**Why "MX"?** MX is SWIFT's name for its ISO 20022 messaging. This
project sits on the MT → MX migration path: the same message
definitions a bank validates today are the ones an MT-to-MX mapping
tool has to produce tomorrow, so the rule catalogue here doubles as a
checklist for that work.

## Honest scope

This is a **business-rule validator for a documented subset**, not a
replacement for official validation:

- It does **not** validate against the official ISO 20022 XSD schemas
  and claims no scheme certification. Structural/schema validation
  (element order, cardinality, datatype facets) is future work — see
  the roadmap.
- It checks the things schemas cannot express well: control sums,
  transaction counts, IBAN checksums, duplicate end-to-end references,
  currency decimal places, date sanity, and similar cross-field rules.
- Currency and IBAN-country coverage is a documented subset
  ([docs/rules.md](docs/rules.md)); unknown-but-well-formed values
  warn instead of failing.
- All sample data is synthetic: fictional names, published example
  IBANs.

## Supported messages

| Message | Version | Root element |
|---|---|---|
| CustomerCreditTransferInitiation | `pain.001.001.09` | `CstmrCdtTrfInitn` |
| FIToFICustomerCreditTransfer | `pacs.008.001.08` | `FIToFICstmrCdtTrf` |

The message type and version are detected from the XML namespace.
Anything else is reported as finding `MXV003`, not a crash.

## Quickstart

Requires Python 3.11+. No runtime dependencies.

```bash
# run without installing
PYTHONPATH=src python -m mx_message_validator samples/valid-pain001.xml

# or install the console script
pip install .
mx-message-validator samples/valid-pain001.xml
```

### Demo

Valid messages — exit code `0`:

```bash
$ PYTHONPATH=src python -m mx_message_validator samples/valid-pain001.xml samples/valid-pacs008.xml
samples/valid-pain001.xml: VALID (pain.001.001.09)
  Summary: 0 error(s), 0 warning(s)
samples/valid-pacs008.xml: VALID (pacs.008.001.08)
  Summary: 0 error(s), 0 warning(s)
```

(Once the sample's requested execution date, 2027-01-15, is in the
past, the pain.001 sample also earns an `MXV020` *warning* — warnings
never change the exit code. That is the rule working as designed.)

Each invalid sample demonstrates exactly one rule — exit code `1`:

```bash
$ PYTHONPATH=src python -m mx_message_validator samples/invalid-iban-checksum.xml
samples/invalid-iban-checksum.xml: INVALID (pain.001.001.09)
  ERRORS (1):
    [MXV016] /Document/CstmrCdtTrfInitn/PmtInf/CdtTrfTxInf[1]/CdtrAcct/Id/IBAN
      IBAN 'NL91ABNA0417164301' fails the mod-97 checksum.
      Fix: Re-check the IBAN digits; the check digits do not match.
  Summary: 1 error(s), 0 warning(s)
```

The other invalid samples trigger `MXV008` (CtrlSum mismatch),
`MXV014` (missing creditor name) and `MXV021` (duplicate
EndToEndId) respectively.

Machine-readable output and structured logs:

```bash
PYTHONPATH=src python -m mx_message_validator --format json samples/invalid-ctrl-sum.xml
PYTHONPATH=src python -m mx_message_validator --verbose samples/valid-pacs008.xml
```

`--format json` prints one object per file with `valid`, `summary`
counts, and `findings` (rule ID, severity, XPath-ish location,
message, remediation). `--verbose` additionally writes structured JSON
log lines (with a per-run correlation ID) to stderr.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Every file valid (warnings allowed) |
| 1 | At least one file has error-severity findings |
| 2 | Usage or I/O error (missing file, input over the size limit, bad arguments) |

Inputs larger than 5 MiB are rejected (override with `--max-bytes`).
DOCTYPE/ENTITY declarations are rejected before parsing (XXE /
entity-expansion protection, rule `MXV002`).

## Library use

```python
from mx_message_validator import validate_bytes

result = validate_bytes(open("message.xml", "rb").read(), source="message.xml")
print(result.valid, result.error_count, result.warning_count)
for finding in result.findings:
    print(finding.rule_id, finding.location, finding.message)
```

The clock is injectable (`validate_bytes(..., now=...)`) so date rules
are deterministically testable.

## Rules

24 rules, `MXV001`–`MXV024`, each with a stable ID, severity,
description and remediation text. Full catalogue:
[docs/rules.md](docs/rules.md). A test asserts the catalogue in code,
the check functions and that document never drift apart.

## Architecture

```
CLI / library caller
        │
        ▼
 size + DOCTYPE guard ──► XML parse ──► namespace recognition
        │                                    │
        ▼                                    ▼
   MXV001/MXV002 findings          message model extraction
                                     (pain.001 / pacs.008)
                                             │
                                             ▼
                                   rule checks (MXV004–MXV024)
                                             │
                                             ▼
                              findings + summary ──► text / JSON
```

Details: [docs/architecture.md](docs/architecture.md) ·
Requirements: [docs/requirements.md](docs/requirements.md) ·
Decisions: [docs/adr/](docs/adr/)

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Per-rule tests (including IBAN mod-97, Decimal control sums, duplicate
detection, XXE rejection, unsupported namespaces), CLI exit codes and
JSON shape, and catalogue/documentation consistency. CI runs the
suite on Python 3.11 and 3.12 plus a smoke check that the samples
produce their documented exit codes.

## Roadmap

1. **XSD validation** against the official ISO 20022 schemas as an
   optional layer (the first feature that would justify a dependency —
   see [ADR 0001](docs/adr/0001-stdlib-only-no-xsd-yet.md)).
2. **SEPA scheme rules** (SCT rulebook subset: mandatory elements,
   character set, amount limits) as a selectable rule profile.
3. **More message types**: `pacs.002` status reports, `pain.002`,
   `camt.053` statements; additional versions per type.
4. **MT-to-MX mapping integration**: validate the MX output of a
   future MT103 → pacs.008 mapper with this catalogue as the
   acceptance test.
5. Full ISO 4217 / IBAN registry coverage, generated from source data
   rather than hand-maintained subsets.

## Licence

Private repository; no licence file. All rights reserved.
