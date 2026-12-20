# Architecture

## Components

| Module | Responsibility |
|---|---|
| `cli.py` | Argument parsing, file I/O, text/JSON rendering, exit codes, structured JSON logging. The only module that touches the filesystem or stdout. |
| `validator.py` | The engine: safety guards, XML parsing, namespace recognition, extraction of a message-type-neutral model, and the rule check functions keyed by catalogue ID. |
| `rules.py` | The rule catalogue as data: ID, severity, title, description, remediation, applicability ([ADR 0002](adr/0002-rule-catalogue-as-data.md)). |
| `reference.py` | Documented reference subsets: supported messages, currency exponents, IBAN country lengths, charge-bearer codes. |
| `iban.py` | ISO 13616 format, country-length and mod-97 checksum logic, isolated so it is unit-testable on its own. |
| `models.py` | `Finding`, `Severity`, `ValidationResult` and their JSON shapes. |

## Data flow

```mermaid
flowchart TD
    A[CLI / library caller] --> B{Size limit and<br/>DOCTYPE guard}
    B -- rejected --> F1[MXV002 finding / exit 2]
    B --> C[XML parse]
    C -- malformed --> F2[MXV001 finding]
    C --> D{Namespace<br/>recognised?}
    D -- no --> F3[MXV003 finding]
    D -- yes --> E[Extract message model<br/>pain.001 or pacs.008]
    E --> G[Rule checks MXV004-MXV024<br/>filtered by applicability]
    G --> H[Findings sorted:<br/>errors first, then rule ID]
    H --> I[Text or JSON output<br/>+ exit code]
```

## Key design points

- **Message-type-neutral model.** pain.001 nests transactions under
  `PmtInf` with the debtor at payment-information level; pacs.008 has
  flat `CdtTrfTxInf` elements with debtor/creditor per transaction.
  Extraction absorbs that difference once, so each rule is written
  against one model instead of twice against two XML shapes.
- **Findings, not exceptions.** Malformed XML, hostile DOCTYPEs and
  unsupported namespaces are findings with rule IDs. The only
  exception the library raises for input is `ValueError` for the size
  limit, which is an operational limit rather than a property of the
  payment message; the CLI maps it to exit code 2.
- **Locations are XPath-ish paths** with sibling indices
  (`/Document/CstmrCdtTrfInitn/PmtInf/CdtTrfTxInf[2]/Cdtr/Nm`), built
  from a parent map, so a finding points at the exact element even in
  a multi-transaction message. Missing elements report the path where
  they were expected.
- **Injectable clock.** Date rules take `now` as a parameter; tests
  pin it, the CLI uses UTC now. No rule reads the wall clock directly.
- **Decimal money** throughout ([ADR 0003](adr/0003-decimal-for-money.md)).
- **Security posture:** reject DOCTYPE/ENTITY before parsing (the
  stdlib parser does not fetch external entities, but internal entity
  expansion is still a denial-of-service vector), cap input size, and
  never log message contents — logs carry counts and metadata only.
