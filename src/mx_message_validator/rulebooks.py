"""Rulebook registry: *which* rulebook, *which* version, checked when.

"Is this message valid?" is incomplete without "against what?".  ISO
20022 message definitions are the base layer; usage guidelines and
scheme rulebooks (SWIFT CBPR+, EPC SEPA rulebooks) overlay them and
change on their own cycles — CBPR+ with SWIFT's annual November
standards release, EPC rulebooks on their own effective dates.  This
registry pins the versions MXscope's catalogue was written against so
every verdict can state its provenance (see docs/rulebooks.md).

Last checked against publisher sources: 21 December 2026.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

MXSCOPE_VERSION = "0.4.0"
RULEBOOKS_LAST_CHECKED = "2026-12-21"


@dataclass(frozen=True)
class Rulebook:
    rulebook_id: str
    name: str
    publisher: str
    version: str
    effective: str
    status: str
    scope: str

    def to_dict(self) -> dict:
        return asdict(self)


RULEBOOKS: dict[str, Rulebook] = {
    rb.rulebook_id: rb
    for rb in (
        Rulebook(
            "iso20022-base",
            "ISO 20022 message definitions",
            "ISO 20022 Registration Authority",
            "pain.001.001.09, pain.002.001.10, pain.008.001.08, "
            "pacs.002.001.10, pacs.004.001.10, pacs.008.001.08, "
            "pacs.009.001.08, pacs.028.001.03, camt.052.001.08, "
            "camt.053.001.08, camt.054.001.08",
            "per message definition",
            "in force",
            "Base layer: element structure, datatypes, code lists and "
            "length limits of the supported definitions. MXscope checks "
            "a documented business-rule subset, not the official XSDs.",
        ),
        Rulebook(
            "swift-cbpr-plus",
            "SWIFT CBPR+ usage guidelines",
            "SWIFT",
            "swift.cbprplus.03 (SR2025)",
            "2025-11-22 (MT/MX coexistence ended)",
            "in force; annual November standards-release cycle",
            "Cross-border payments and reporting over the base "
            "definitions (pacs.008.001.08 / pacs.009.001.08 / "
            "pacs.004.001.10 / pacs.028.001.03 in CBPR+), "
            "published in SWIFT MyStandards. One transaction per "
            "message; UETR mandatory, lower-case UUIDv4, unchanged "
            "across hops.",
        ),
        Rulebook(
            "epc-sct-2025-v1.2",
            "EPC SEPA Credit Transfer Rulebook",
            "European Payments Council",
            "2025 SCT v1.2 (EPC125-05)",
            "2026-09-30 (v1.0 effective 2025-10-05)",
            "in force",
            "SEPA credit transfer scheme rules: EUR, SLEV charging, "
            "IBAN account identification, structured/hybrid addresses.",
        ),
        Rulebook(
            "epc-sct-inst-2025-v1.2",
            "EPC SEPA Instant Credit Transfer Rulebook",
            "European Payments Council",
            "2025 SCT Inst v1.2 (EPC004-16)",
            "2026-09-30 (v1.0 effective 2025-10-05 under the "
            "Instant Payments Regulation)",
            "in force",
            "SEPA Instant (SCT Inst) scheme rules: EUR, SLEV, IBAN, "
            "INST instrument declaration, structured/hybrid addresses.",
        ),
        Rulebook(
            "epc-sdd-2025-v1.2",
            "EPC SEPA Direct Debit Core Rulebook",
            "European Payments Council",
            "2025 SDD Core v1.2 (EPC016-06)",
            "2026-09-30 (v1.0 effective 2025-10-05)",
            "in force",
            "SEPA direct-debit scheme rules: EUR, SLEV charging, IBAN "
            "account identification, mandate reference and creditor "
            "identifier on pain.008 collections.",
        ),
        Rulebook(
            "epc-address-guidance",
            "EPC guidance on postal addresses in SEPA payments",
            "European Payments Council",
            "EPC153-22 v2.2",
            "hybrid address available since 2025-11",
            "in force; removal of fully unstructured addresses was "
            "planned for 2026-11-14 (SWIFT CBPR+) / 2026-11-15 (EPC) "
            "and has been DEFERRED (SWIFT SR2026 deferral 2026-08-27; "
            "EPC rulebook v1.2 + PSMB decision 2026-10-29) with no new "
            "end date as of Dec 2026 — unstructured still accepted",
            "Structured / hybrid / unstructured postal-address forms "
            "for debtor, creditor and agent parties.",
        ),
        Rulebook(
            "mxscope-business-rules",
            "MXscope business rules",
            "MXscope",
            f"v{MXSCOPE_VERSION}",
            RULEBOOKS_LAST_CHECKED,
            "in force",
            "Cross-field checks no single rulebook states as such: "
            "control sums, count reconciliation, duplicate references, "
            "statement accounting equation, security guards. Each such "
            "rule says so in the catalogue instead of borrowing a "
            "publisher's authority.",
        ),
    )
}

# Which rulebooks a verdict cites, per applied scheme profile.  The
# base ISO definition and MXscope's own rules are always in the list;
# the profile adds its scheme rulebook(s).  Generic cites base +
# MXscope only, and says so.
_PROFILE_RULEBOOK_IDS: dict[str, tuple[str, ...]] = {
    "generic": ("iso20022-base", "mxscope-business-rules"),
    "sepa": (
        "iso20022-base",
        "epc-sct-2025-v1.2",
        "epc-sdd-2025-v1.2",
        "epc-address-guidance",
        "mxscope-business-rules",
    ),
    "sepa-instant": (
        "iso20022-base",
        "epc-sct-inst-2025-v1.2",
        "epc-address-guidance",
        "mxscope-business-rules",
    ),
    "cross-border": (
        "iso20022-base",
        "swift-cbpr-plus",
        "epc-address-guidance",
        "mxscope-business-rules",
    ),
}

_PROFILE_LABELS: dict[str, tuple[str, ...]] = {
    "generic": (),
    "sepa": (
        "EPC 2025 SCT / SDD Core Rulebooks v1.2",
        "EPC address guidance EPC153-22 v2.2",
    ),
    "sepa-instant": (
        "EPC 2025 SCT Inst Rulebook v1.2",
        "EPC address guidance EPC153-22 v2.2",
    ),
    "cross-border": (
        "SWIFT CBPR+ (swift.cbprplus.03)",
        "EPC/SWIFT postal-address guidance (hybrid since Nov 2025; "
        "unstructured removal deferred)",
    ),
}


def validated_against(
    profile: str, message_type: str | None
) -> tuple[list[str], list[dict]]:
    """Provenance for one verdict: human labels + registry entries."""
    ids = _PROFILE_RULEBOOK_IDS.get(profile, _PROFILE_RULEBOOK_IDS["generic"])
    entries = [RULEBOOKS[rulebook_id].to_dict() for rulebook_id in ids]
    if message_type is None:
        labels = [
            "message type unrecognised — no ISO 20022 definition applied",
            f"MXscope rules v{MXSCOPE_VERSION}",
        ]
        return labels, entries
    labels = [f"ISO 20022 {message_type}"]
    labels.extend(_PROFILE_LABELS.get(profile, ()))
    if profile == "generic":
        labels.append("no scheme rulebook (generic profile)")
    labels.append(f"MXscope rules v{MXSCOPE_VERSION}")
    return labels, entries
