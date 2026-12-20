# ADR 0002: Rule catalogue as data, with stable IDs

Status: accepted

## Context

A validator's value is its rules. If rules exist only as scattered
`if` statements, there is no single place to answer "what do we
check, how severe is it, and what should the sender fix?" — and
documentation inevitably drifts from behaviour. Consumers (CI gates,
future MT-to-MX mapping tests) also need identifiers that do not
change meaning between releases.

## Decision

Every rule is declared once in `rules.py` as data: stable ID
(`MXV001`…), severity, title, description, remediation text and
message-type applicability. Check functions in `validator.py` are
keyed by ID and obtain severity/remediation from the catalogue.
`docs/rules.md` is generated from the same data, and a test asserts
catalogue, checks and documentation stay in sync. IDs are never
reused or renumbered; new rules append.

Severity policy: error = would be rejected/misrouted or breaks a
stated business rule; warning = suspicious but possibly legitimate
(clock skew, past execution date, currency outside the documented
subset). Only errors affect validity and the CLI exit code.

## Consequences

- The catalogue doubles as user documentation and as an acceptance
  checklist for related work (e.g. validating MT-to-MX mapper output).
- Adding a rule is a three-step, test-enforced change: catalogue
  entry, check function, regenerated docs.
- Slight indirection: reading a check means consulting the catalogue
  for its severity and remediation. Accepted deliberately.
