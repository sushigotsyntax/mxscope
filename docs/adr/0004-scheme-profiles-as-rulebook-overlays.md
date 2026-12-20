# ADR 0004: Scheme profiles as rulebook overlays

## Status

Accepted (v2).

## Context

The same ISO 20022 message definition carries different payments under
different schemes: a `pacs.008` in SEPA traffic must be EUR, `SLEV`
charges, IBAN-identified; the same definition in a correspondent
chain carries a UETR, agent BICs and `DEBT`/`SHAR`/`CRED` charges, and
`SLEV` there is an error. v1 validated one implicit rulebook
("generic"), which silently passes messages a scheme would reject and
cannot express "valid, but not for SEPA".

Alternatives considered:

1. **Separate validators per scheme** — duplicates the base catalogue
   four times; rule IDs drift; the interesting comparison (same
   message, different verdict) becomes impossible to show.
2. **Scheme checks as warnings in the base catalogue** — a SEPA
   message in USD is not "suspicious", it is rejected; severity would
   lie, and generic users would drown in scheme noise.
3. **Profile overlays on one catalogue** (chosen): base rules always
   run; profile rules (MXV039–MXV046) declare
   `applies_to="profile:sepa,sepa-instant (pain.001,pacs.008)"` and run
   only under those profiles for those families.

## Decision

- Profiles: `generic` (default rulebook), `sepa`, `sepa-instant`,
  `cross-border`. CLI `--profile`, library `profile=` parameter,
  default `auto`.
- Auto-detection from message signals (`SvcLvl`/`LclInstrm` codes,
  UETR + currency/charges on pacs.008), documented in
  [message-map.md](../message-map.md); explicit profile overrides.
- The applied profile and its source (auto/explicit) are always
  reported in text and JSON output — a verdict without its rulebook
  is not reproducible.
- Profile rules get ordinary catalogue IDs, severities and
  remediations; the catalogue-consistency test covers them like any
  other rule.
- Channel/usage-guideline variation is documented, not encoded: no
  public citable rulebook, no invented rules. A documented channel
  rulebook later becomes another overlay.

## Consequences

- One catalogue, four verdicts: the same file can be VALID
  cross-border and INVALID SEPA, and the output says why.
- Detection heuristics are necessarily approximate; that is why the
  applied profile is printed and overridable, and why detection
  signals are conservative (declared codes first, inference last).
- New schemes (e.g. a domestic instant scheme) are additive: new
  profile name, new MXV rules, detection signal, docs row.
