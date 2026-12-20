# ADR 0005: Rulebook provenance is part of every verdict

Status: accepted (21 Dec 2026, MXscope v0.3.0)

## Context

Scheme rulebooks change under the validator: SWIFT CBPR+ follows an
annual November standards-release cycle (swift.cbprplus.03 / SR2025 in
force since MT/MX coexistence ended 22 Nov 2025), EPC SEPA rulebooks
version independently (2025 SCT/SCT Inst v1.2 effective 30 Sep 2026),
and postal-address requirements moved twice in a year (hybrid
available Nov 2025; unstructured removal planned Nov 2026, then
deferred with no new date). A verdict that does not state which
rulebook version produced it becomes unreproducible the moment any of
those move — and silently wrong if a severity (e.g. unstructured
address) should have flipped.

## Decision

- A **rulebook registry in code** (`rulebooks.py`) pins each rulebook's
  ID, publisher, version, effective date, status and scope, with a
  last-checked date.
- Every catalogue rule carries a **`source`** registry ID; findings
  repeat it in JSON, and scheme/address findings show it in text.
- Every result carries **provenance**: `validated_against` labels,
  full `rulebooks` entries and `mxscope_version` (JSON), and a
  "Validated against:" line (text). The generic profile explicitly
  cites no scheme rulebook.
- Severity encodes regulatory status where it is genuinely in flux:
  fully unstructured address is a warning (MXV050) *because* removal
  was deferred; promoting it is a one-line change when a date lands.
- Adoption process for new versions is documented in
  [../rulebooks.md](../rulebooks.md#maintenance-adopting-a-new-rulebook-version).

## Alternatives considered

- **Provenance in docs only.** Rejected: docs drift from the binary
  that produced a given verdict; the output itself must carry it.
- **Version the whole catalogue as one blob.** Rejected: rulebooks
  move independently (CBPR+ vs EPC vs address guidance), so a single
  version cannot say what changed.
- **Error on unstructured addresses now** (anticipating removal).
  Rejected: it would false-fail messages schemes currently accept —
  the honest-scope rule (NFR-07) cuts both ways.

## Consequences

- JSON gains additive fields only; existing consumers are unaffected.
- Text output gains one line per file; README demos show it verbatim.
- Maintainers must bump the registry when publishers move — the
  last-checked date makes staleness visible instead of silent.
