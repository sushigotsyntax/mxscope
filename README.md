# MXscope — ISO 20022 message validator

MXscope is a business-rule validator for ISO 20022 (MX) messages across
the payment lifecycle — initiation (`pain.001`), interbank settlement
(`pacs.008`), cover payments (`pacs.009` COV), status reports
(`pain.002`/`pacs.002`) and account reporting (`camt.053`/`camt.054`) —
written in dependency-free Python. Because the same message definition
carries different rulebooks under different schemes, validation runs
under a **scheme profile** (`generic`, `sepa`, `sepa-instant`,
`cross-border`; auto-detected by default): a `pacs.008` can be valid
cross-border and invalid as SEPA, and MXscope shows both verdicts and
why. The domain model is documented in
[docs/message-map.md](docs/message-map.md).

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

| Message | Version | Business purpose |
|---|---|---|
| CustomerCreditTransferInitiation | `pain.001.001.09` | Customer instructs credit transfers |
| CustomerPaymentStatusReport | `pain.002.001.10` | Bank reports initiation acceptance/rejection |
| FIToFIPaymentStatusReport | `pacs.002.001.10` | Interbank payment status |
| FIToFICustomerCreditTransfer | `pacs.008.001.08` | Interbank leg of a customer payment |
| FIToFIFinInstnCdtTrf | `pacs.009.001.08` | FI transfer; COV variant covers a customer payment |
| BankToCustomerStatement | `camt.053.001.08` | Account statement (balances + entries, reconciled) |
| BankToCustomerDebitCreditNotification | `camt.054.001.08` | Intraday debit/credit advice |

The message type and version are detected from the XML namespace.
Anything else is reported as finding `MXV003`, not a crash. Who sends
what to whom, and how the messages chain into one payment lifecycle:
[docs/message-map.md](docs/message-map.md).

### Scheme profiles

`--profile {auto,generic,sepa,sepa-instant,cross-border}` (default
`auto`). Auto-detection: `LclInstrm`/`SvcLvl` = `INST` → sepa-instant;
`SvcLvl` = `SEPA` → sepa; `pacs.008` with UETR and non-EUR or
DEBT/SHAR/CRED charges → cross-border; otherwise generic. The applied
profile is always printed. Profile rules (`MXV039`–`MXV046`) encode
the scheme rulebooks: SEPA is EUR/`SLEV`/IBAN-only, SEPA Instant must
declare `INST`, cross-border requires UETR + agent BICs and forbids
`SLEV`. See [ADR 0004](docs/adr/0004-scheme-profiles-as-rulebook-overlays.md).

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
$ PYTHONPATH=src python -m mx_message_validator samples/valid-pain001.xml samples/valid-pacs008.xml samples/valid-pacs002.xml samples/valid-pain002.xml samples/valid-pacs009-cov.xml samples/valid-camt053.xml samples/valid-camt054.xml
samples/valid-pain001.xml: VALID (pain.001.001.09)
  Profile: generic (auto-detected)
  Summary: 0 error(s), 0 warning(s)
samples/valid-pacs008.xml: VALID (pacs.008.001.08)
  Profile: cross-border (auto-detected)
  Summary: 0 error(s), 0 warning(s)
samples/valid-pacs002.xml: VALID (pacs.002.001.10)
  Profile: generic (auto-detected)
  Summary: 0 error(s), 0 warning(s)
samples/valid-pain002.xml: VALID (pain.002.001.10)
  Profile: generic (auto-detected)
  Summary: 0 error(s), 0 warning(s)
samples/valid-pacs009-cov.xml: VALID (pacs.009.001.08)
  Profile: generic (auto-detected), variant: COV
  Summary: 0 error(s), 0 warning(s)
samples/valid-camt053.xml: VALID (camt.053.001.08)
  Profile: generic (auto-detected)
  Summary: 0 error(s), 0 warning(s)
samples/valid-camt054.xml: VALID (camt.054.001.08)
  Profile: generic (auto-detected)
  Summary: 0 error(s), 0 warning(s)
```

(Once the sample's requested execution date, 2027-01-15, is in the
past, the pain.001 sample also earns an `MXV020` *warning* — warnings
never change the exit code. That is the rule working as designed.)

Each invalid sample demonstrates exactly one rule — exit code `1`:

```bash
$ PYTHONPATH=src python -m mx_message_validator samples/invalid-iban-checksum.xml
samples/invalid-iban-checksum.xml: INVALID (pain.001.001.09)
  Profile: generic (auto-detected)
  ERRORS (1):
    [MXV016] /Document/CstmrCdtTrfInitn/PmtInf/CdtTrfTxInf[1]/CdtrAcct/Id/IBAN
      IBAN 'NL91ABNA0417164301' fails the mod-97 checksum.
      Fix: Re-check the IBAN digits; the check digits do not match.
  Summary: 1 error(s), 0 warning(s)
```

The other invalid samples trigger `MXV008` (CtrlSum mismatch),
`MXV014` (missing creditor name), `MXV021` (duplicate EndToEndId),
`MXV026` (RJCT status without a reason code), `MXV030` (cover payment
missing the underlying creditor), `MXV037` (statement balances do not
reconcile: OPBD + entries ≠ CLBD) and `MXV039` (SEPA profile, non-EUR
currency — auto-detected from `SvcLvl` = SEPA).

Same message, different rulebook — the pacs.008 sample is valid
cross-border (above) and invalid as SEPA:

```bash
$ PYTHONPATH=src python -m mx_message_validator --profile sepa samples/valid-pacs008.xml
samples/valid-pacs008.xml: INVALID (pacs.008.001.08)
  Profile: sepa (explicit)
  ERRORS (2):
    [MXV040] /Document/FIToFICstmrCdtTrf/CdtTrfTxInf[1]/ChrgBr
      ChrgBr SHAR under the sepa profile; SEPA charges must be SLEV.
      Fix: Set ChrgBr to SLEV.
    [MXV040] /Document/FIToFICstmrCdtTrf/CdtTrfTxInf[2]/ChrgBr
      ChrgBr SHAR under the sepa profile; SEPA charges must be SLEV.
      Fix: Set ChrgBr to SLEV.
  WARNINGS (1):
    [MXV042] /Document
      No SvcLvl/Cd = SEPA declared under the sepa profile.
      Fix: Add SvcLvl/Cd = SEPA, or confirm the channel implies it.
  Summary: 2 error(s), 1 warning(s)
```

Machine-readable output and structured logs:

```bash
PYTHONPATH=src python -m mx_message_validator --format json samples/invalid-ctrl-sum.xml
PYTHONPATH=src python -m mx_message_validator --verbose samples/valid-pacs008.xml
```

`--format json` prints one object per file with `profile`,
`profile_source`, `variant` (pacs.009 COV/core), `valid`, `summary`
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
are deterministically testable, and `profile=` forces a scheme rulebook
(`result.profile` / `result.variant` report what was applied).

## Rules

46 rules, `MXV001`–`MXV046`, each with a stable ID, severity,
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
                                     (pain/pacs/camt families)
                                             │
                                             ▼
                                   rule checks (MXV004–MXV046)
                                   + scheme profile overlay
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
2. **Deeper scheme rulebooks**: SEPA character set / amount limits,
   SCT Inst timeout and recall flows, gpi tracker status codes —
   as further profile rules, not new catalogues.
3. **More message types**: `pacs.004` payment returns, `pacs.028`
   status requests, `camt.052` intraday reports; additional versions
   per type.
4. **MT-to-MX mapping integration**: validate the MX output of a
   future MT103 → pacs.008 mapper with this catalogue as the
   acceptance test.
5. Full ISO 4217 / IBAN registry coverage, generated from source data
   rather than hand-maintained subsets.

## Licence

Private repository; no licence file. All rights reserved.
