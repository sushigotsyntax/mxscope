# ADR 0003: Decimal for all money arithmetic

Status: accepted

## Context

Control-sum validation compares a declared total against the sum of
transaction amounts. In binary floating point, `0.10 + 0.20 != 0.30`,
so a float-based comparison would flag correct messages and need
epsilon hacks that then mask real one-cent mismatches — exactly the
errors this tool exists to catch. Amount decimal-place checks also
need the exact textual exponent, which float destroys.

## Decision

Amounts are parsed with `decimal.Decimal` directly from the XML text
and never converted to float. CtrlSum comparison is exact equality.
Decimal-place counting uses the Decimal exponent. A regression test
covers the `0.10 + 0.20 = 0.30` case.

## Consequences

- Exact, explainable comparisons; findings quote the precise
  declared and computed totals.
- Negligible performance cost at message scale.
- Any future currency conversion must also stay in Decimal and state
  its rounding mode explicitly.
