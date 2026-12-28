# Requirements

## Functional

| ID | Requirement |
|---|---|
| FR-01 | Validate `pain.001.001.09`, `pain.002.001.10`, `pain.008.001.08`, `pacs.002.001.10`, `pacs.004.001.10`, `pacs.008.001.08`, `pacs.009.001.08` (incl. COV variant detection), `pacs.028.001.03`, `camt.052.001.08`, `camt.053.001.08` and `camt.054.001.08`, detected from the XML namespace. |
| FR-02 | Report unsupported message types/versions as a finding (`MXV003`), never as a crash. |
| FR-03 | Apply a catalogue of business rules, each with a stable ID, severity (error/warning), description and remediation text ([rules.md](rules.md)). |
| FR-04 | Each finding carries rule ID, severity, source rulebook, XPath-ish location, message and remediation. |
| FR-05 | A result reports overall validity (no error-severity findings) plus error/warning counts. |
| FR-06 | CLI accepts one or more files; text output groups findings by severity; `--format json` emits the same data machine-readably. |
| FR-07 | Exit codes: 0 valid, 1 validation errors, 2 usage/IO error. |
| FR-08 | Usable as a library (`validate_bytes` / `validate_text`) with an injectable clock for date rules. |
| FR-09 | Ship synthetic sample messages: a valid sample per supported type, plus invalid variants each demonstrating specific rules. |
| FR-10 | Status reports: known status codes, RJCT requires a reason code, original message/transaction references required (MXV025–MXV028). |
| FR-11 | pacs.009: agent BICs required; COV variant requires underlying debtor/creditor names; core variant reported, not flagged (MXV029–MXV030). |
| FR-12 | camt.053/054: account identification, statement ID, balance types, credit/debit indicators, entry amounts/dates, camt.053 accounting equation OPBD + credits − debits = CLBD (MXV031–MXV038). |
| FR-13 | Scheme profiles generic/sepa/sepa-instant/cross-border as rulebook overlays (MXV039–MXV046), auto-detected from message signals, explicit `--profile` overrides; applied profile + source always reported in text and JSON ([ADR 0004](adr/0004-scheme-profiles-as-rulebook-overlays.md)). |
| FR-14 | Domain documentation: message families, payment lifecycle, scheme matrix and channel/usage-guideline framing ([message-map.md](message-map.md)). |
| FR-15 | Rulebook provenance: registry of rulebook versions in force (ISO base, SWIFT CBPR+ swift.cbprplus.03, EPC 2025 SCT/SCT Inst v1.2, EPC address guidance EPC153-22 v2.2, MXscope rules); every rule carries its source; every verdict states validated-against labels + registry entries + MXscope version in text and JSON ([rulebooks.md](rulebooks.md), [ADR 0005](adr/0005-rulebook-provenance.md)). |
| FR-16 | Postal addresses classified structured/hybrid/unstructured; structured/hybrid require TwnNm + Ctry, Ctry is ISO 3166-1 alpha-2, hybrid ≤2 AdrLine × 70 characters, unstructured warns under scheme profiles while Nov 2026 removal is deferred, town duplication warns (MXV047–MXV051). |
| FR-17 | CBPR+ tightening under cross-border: one transaction per pacs.002/pacs.004/pacs.008/pacs.009/pacs.028, UETR lower-case UUIDv4 (MXV052–MXV053). |
| FR-18 | pacs.004 payment return: original message/transaction references, return reason code required, returned amount never exceeds the original (MXV054–MXV057). |
| FR-19 | pain.008 direct debit initiation: PmtMtd DD + sequence type, mandate reference/signature date, creditor scheme identification, collection date sanity (MXV058–MXV062); SEPA profile overlays apply under EPC SDD Core rulebook. |
| FR-20 | pacs.028 payment status request: original message reference plus at least one transaction-level reference (MXV063–MXV064). |
| FR-21 | camt.052 interim account report reuses statement rules (MXV031–MXV036, MXV038); final-balance types in an interim report warn (MXV065). |

## Non-functional

| ID | Requirement |
|---|---|
| NFR-01 | Python 3.11+ standard library only; zero runtime dependencies ([ADR 0001](adr/0001-stdlib-only-no-xsd-yet.md)). |
| NFR-02 | Money arithmetic uses `Decimal`, never float ([ADR 0003](adr/0003-decimal-for-money.md)). |
| NFR-03 | Hostile input is safe: input size limit (default 5 MiB) and DOCTYPE/ENTITY rejection before parsing (XXE / billion-laughs). |
| NFR-04 | Bad input produces findings or a clean exit-2 error, never a traceback. |
| NFR-05 | Structured JSON logging to stderr behind `--verbose`, with a per-run correlation ID. |
| NFR-06 | Rule catalogue, check functions and documentation are kept in sync by an automated test. |
| NFR-07 | Honest scope: no claim of official XSD or scheme validation; documented subsets warn rather than false-fail. |
| NFR-08 | Synthetic data only in samples and tests; no real account data, no employer references. |
| NFR-09 | CI on Python 3.11 and 3.12: full test suite plus sample smoke checks with expected exit codes. |
| NFR-10 | Validation time is linear in message size: element locations are indexed in one pass, never by rescanning siblings per field. Regression-tested with a synthetic 4,000-transaction pain.001 (`tests/test_large_messages.py`). |

## Out of scope for now

Official XSD validation, full scheme rulebooks (character sets, amount
limits, recall flows), channel-specific usage guidelines (documented
in [message-map.md](message-map.md), not encoded without a citable rulebook), message
types beyond the eleven supported, additional versions, full
ISO 4217/IBAN registries, and any network service or UI. See the
README roadmap.
