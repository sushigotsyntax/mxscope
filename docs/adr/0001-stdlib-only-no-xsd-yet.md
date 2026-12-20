# ADR 0001: Standard library only; no XSD validation in v1

Status: accepted

## Context

Validating ISO 20022 messages has two layers: structural validation
against the official XSD schemas, and business-rule validation
(control sums, checksums, duplicates, date sanity) that schemas
cannot express. Python's standard library has no XSD validator, so
the structural layer would require a third-party dependency
(e.g. `xmlschema` or `lxml`) plus vendoring the official schemas.

This is a CLI/library tool, not a web service: no framework, database
or server stack is needed, and every dependency is supply-chain and
maintenance surface.

## Decision

v1 uses the Python 3.11+ standard library only, with zero runtime
dependencies, and implements the business-rule layer. The README
states plainly that this is not a replacement for official XSD or
scheme validation.

## Consequences

- Install is trivial and audit surface is minimal; CI needs no
  dependency resolution.
- Structural errors the XSD would catch (element order, unexpected
  elements, datatype facets) are not reported in v1. The rules that
  do exist are the cross-field checks schemas cannot do.
- Adding XSD validation later is an additive, optional layer — and
  the point at which introducing one well-chosen dependency becomes
  justified and should be recorded in a new ADR.
