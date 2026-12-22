# Rulebooks: what MXscope validates against, and which version

"Is this message valid?" is an incomplete question. The complete one
is "valid **against which rulebook, which version, effective when?**"
ISO 20022 definitions are only the base layer; the rules that actually
reject payments live in usage guidelines and scheme rulebooks layered
on top, and those change on their own cycles. MXscope therefore pins
the versions its catalogue was written against, states them in every
verdict, and tags every rule with its source.

**Last checked against publisher sources: 21 December 2026.**

## The layers

```mermaid
flowchart TD
    A["ISO 20022 message definitions<br/>(base layer: structure, datatypes, code lists)"]
    B["Usage guidelines / scheme rulebooks<br/>SWIFT CBPR+ · EPC SCT / SCT Inst"]
    C["MXscope business rules<br/>(cross-field checks, stated as our own)"]
    A --> B --> C
    C --> D["Verdict + provenance:<br/>profile, rulebook versions, MXscope version"]
```

1. **ISO 20022 base** — the message definitions themselves
   (`pain.001.001.09`, `pacs.008.001.08`, …): element structure,
   datatype facets (Max35Text, Max140Text), enumerations. MXscope
   checks a documented subset of these without the official XSDs
   (see [ADR 0001](adr/0001-stdlib-only-no-xsd-yet.md)).
2. **Usage guidelines / scheme rulebooks** — who may send what, with
   which values, under which scheme: SWIFT CBPR+ for cross-border,
   the EPC rulebooks for SEPA. This is where "one transaction per
   message", "charges are SLEV" and "hybrid addresses" live. The same
   `pacs.008.001.08` is a different payment under each.
3. **MXscope business rules** — cross-field checks no single rulebook
   states as such (control sums, count reconciliation, the camt.053
   accounting equation, duplicate references, XXE guards). These are
   labelled `mxscope-business-rules` in the catalogue instead of
   borrowing a publisher's authority.

## Versions in force (as pinned by MXscope v0.4.0)

| Rulebook (registry ID) | Publisher | Version | Effective | Status / scope |
|---|---|---|---|---|
| `iso20022-base` | ISO 20022 Registration Authority | pain.001.001.09, pain.002.001.10, pain.008.001.08, pacs.002.001.10, pacs.004.001.10, pacs.008.001.08, pacs.009.001.08, pacs.028.001.03, camt.052.001.08, camt.053.001.08, camt.054.001.08 | per definition | In force. Base layer only; MXscope is not XSD validation. |
| `swift-cbpr-plus` | SWIFT | swift.cbprplus.03 (SR2025) | 22 Nov 2025 — MT/MX coexistence ended | In force; **annual November standards-release cycle**, usage guidelines published in SWIFT MyStandards. Cross-border pacs.008.001.08 / pacs.009.001.08 / pacs.004.001.10 / pacs.028.001.03: one transaction per message (MXV052), UETR mandatory lower-case UUIDv4 unchanged across hops (MXV044/MXV053). |
| `epc-sct-2025-v1.2` | European Payments Council | 2025 SCT v1.2 (EPC125-05) | 30 Sep 2026 (v1.0 effective 5 Oct 2025) | In force. SEPA credit transfer: EUR, SLEV, IBAN (MXV039–MXV042). |
| `epc-sct-inst-2025-v1.2` | European Payments Council | 2025 SCT Inst v1.2 (EPC004-16) | 30 Sep 2026 (v1.0 effective 5 Oct 2025 under the Instant Payments Regulation) | In force. SEPA Instant: EUR, SLEV, IBAN, INST declaration (MXV043). |
| `epc-sdd-2025-v1.2` | European Payments Council | 2025 SDD Core v1.2 (EPC016-06) | 30 Sep 2026 (v1.0 effective 5 Oct 2025) | In force. SEPA direct debit: EUR, SLEV, IBAN, mandate reference + creditor identifier (MXV059–MXV060). Note the EPC interbank return is pacs.004.001.09; MXscope supports the CBPR+ pacs.004.001.10, so a SEPA-profile verdict on a return is indicative, not scheme certification. |
| `epc-address-guidance` | European Payments Council | EPC153-22 v2.2 | Hybrid address available since Nov 2025 | In force; unstructured-address removal **deferred**, no new end date (see timeline below). Postal-address forms (MXV047–MXV051). |
| `mxscope-business-rules` | MXscope | v0.4.0 | 21 Dec 2026 | Cross-field catalogue rules, labelled as our own. |

The registry lives in code (`src/mx_message_validator/rulebooks.py`);
every rule in [rules.md](rules.md) carries its source registry ID, and
every finding repeats it in JSON (`source` field).

## Provenance in output

Every verdict states what it was validated against. Text:

```text
samples/valid-pacs008.xml: VALID (pacs.008.001.08)
  Profile: cross-border (auto-detected)
  Validated against: ISO 20022 pacs.008.001.08 · SWIFT CBPR+ (swift.cbprplus.03) · EPC/SWIFT postal-address guidance (hybrid since Nov 2025; unstructured removal deferred) · MXscope rules v0.4.0
  Summary: 0 error(s), 0 warning(s)
```

JSON adds `validated_against` (labels), `rulebooks` (full registry
entries: publisher, version, effective, status, scope) and
`mxscope_version` per file — additive fields; earlier keys are
unchanged. The `generic` profile cites base ISO + MXscope rules only
and says "no scheme rulebook", because claiming a scheme verdict
without applying one would be exactly the false precision this tool
avoids.

## Postal addresses: the moving target

Three forms exist today for debtor/creditor/agent `PstlAdr`:

| Form | Shape | Since |
|---|---|---|
| Fully structured | `TwnNm` + `Ctry` mandatory, structured elements (`StrtNm`, `PstCd`, …), **no** `AdrLine` | ISO 20022 base |
| Hybrid | `TwnNm` + `Ctry` + up to 2 `AdrLine` × 70 characters | Nov 2025 |
| Fully unstructured | `AdrLine` only | legacy; removal planned, then deferred |

Timeline:

- **Nov 2025** — hybrid address becomes available (SWIFT CBPR+ and
  EPC), as the migration path off unstructured free text.
- **14 Nov 2026 (SWIFT CBPR+) / 15 Nov 2026 (EPC)** — removal of fully
  unstructured addresses was planned to take effect.
- **27 Aug 2026** — SWIFT defers the SR2026 payments changes.
- **30 Sep 2026** — EPC 2025 SCT / SCT Inst rulebooks v1.2 take
  effect, delaying the EPC side.
- **29 Oct 2026** — EPC PSMB decision confirms the delay.
- **Dec 2026 (now)** — no new end date published; unstructured
  addresses are still accepted.

What MXscope does about it: structured/hybrid completeness and hybrid
limits are **errors** (MXV047–MXV049 — those forms are defined now);
fully unstructured under a scheme profile is a **warning** (MXV050)
whose remediation says migrate to hybrid/structured — encoding the
deferral reasoning in the severity, so the day a new removal date is
published, promoting MXV050 to error is a one-line catalogue change
with a test, not a redesign. Town-name duplication across `TwnNm` and
`AdrLine` (MXV051) catches the classic half-finished migration.

## Maintenance: adopting a new rulebook version

Rulebooks move annually (SWIFT November standards release) or by EPC
effective date, so this is a process, not an event:

1. **Check the publisher source** (MyStandards for CBPR+, EPC
   rulebook library) and note version, effective date, and what
   changed for the message types MXscope supports.
2. **Bump the registry** (`rulebooks.py`): version, effective,
   status, `RULEBOOKS_LAST_CHECKED`. The verdict provenance changes
   the moment this lands — which is the point.
3. **Diff the rules**: new/changed requirements become new rule IDs
   (IDs never change meaning, [ADR 0002](adr/0002-rule-catalogue-as-data.md));
   a severity change (e.g. MXV050 warning → error when unstructured
   removal lands) is recorded in the rule description with the date
   and source.
4. **Samples + tests** for every changed rule, including a
   same-message/different-rulebook-version case where behaviour flips.
5. **Regenerate [rules.md](rules.md)** and update this page's table
   and timeline; the catalogue-consistency test fails until code,
   checks and docs agree.

## Sources

- CBPR+ overview, coexistence end, one-transaction and UETR rules:
  <https://mt-mx-parser.zagtrader.com/guides/cbpr-plus-cross-border-payments-iso-20022>
  and <https://mt-mx-parser.zagtrader.com/mx/pacs.008>
- Structured/hybrid/unstructured addresses and the Nov 2026 deferral:
  <https://wislacode.com/blog/iso-20022-structured-addresses-what-becomes-mandatory-in-november-2026/>
- EPC 2025 SCT Inst rulebook v1.2:
  <https://www.europeanpaymentscouncil.eu/document-library/rulebooks/2025-sepa-instant-credit-transfer-rulebook-version-1-2>

Secondary sources are cited as checked on 21 Dec 2026; the publishers
(SWIFT MyStandards, EPC) remain the authority when adopting a version.
