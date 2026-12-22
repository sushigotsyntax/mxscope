"""The rule catalogue, as data.

Every rule the validator can report is declared here exactly once, with
a stable ID that never changes meaning (see docs/adr/0002).  Check
functions live in ``validator.py`` and are keyed by these IDs; a test
asserts the catalogue, the checks and ``docs/rules.md`` stay in sync.

Every rule also names its *source* rulebook (registry in
``rulebooks.py``, provenance in ``docs/rulebooks.md``): the base ISO
20022 definition, a scheme rulebook (SWIFT CBPR+, EPC), or MXscope's
own cross-field business rules — stated as such rather than borrowing
a publisher's authority.

Severity policy: *error* = the message would be rejected or misrouted
by a receiving system, or breaks a stated business rule.  *warning* =
suspicious but possibly legitimate (clock skew, a date already past, a
currency outside our documented subset).  Only errors make a message
invalid / drive exit code 1.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Severity


@dataclass(frozen=True)
class Rule:
    rule_id: str
    severity: Severity
    title: str
    description: str
    remediation: str
    applies_to: str  # "all", comma-list of families, or "profile:<name> (...)"
    source: str = "mxscope-business-rules"  # rulebook registry ID


# Provenance per rule.  A test asserts every catalogue ID appears here
# and that each source is a registered rulebook.
_SOURCES: dict[str, str] = {
    "MXV001": "mxscope-business-rules",   # tool safety guard
    "MXV002": "mxscope-business-rules",   # tool safety guard
    "MXV003": "iso20022-base",
    "MXV004": "iso20022-base",
    "MXV005": "iso20022-base",
    "MXV006": "mxscope-business-rules",
    "MXV007": "mxscope-business-rules",   # cross-field reconciliation
    "MXV008": "mxscope-business-rules",
    "MXV009": "iso20022-base",
    "MXV010": "iso20022-base",
    "MXV011": "iso20022-base",
    "MXV012": "mxscope-business-rules",   # documented-subset warning
    "MXV013": "iso20022-base",
    "MXV014": "iso20022-base",
    "MXV015": "iso20022-base",            # ISO 13616
    "MXV016": "iso20022-base",
    "MXV017": "iso20022-base",            # ISO 9362
    "MXV018": "iso20022-base",
    "MXV019": "iso20022-base",
    "MXV020": "mxscope-business-rules",
    "MXV021": "mxscope-business-rules",
    "MXV022": "iso20022-base",
    "MXV023": "iso20022-base",
    "MXV024": "iso20022-base",
    "MXV025": "iso20022-base",
    "MXV026": "mxscope-business-rules",
    "MXV027": "mxscope-business-rules",
    "MXV028": "mxscope-business-rules",
    "MXV029": "mxscope-business-rules",
    "MXV030": "mxscope-business-rules",
    "MXV031": "mxscope-business-rules",
    "MXV032": "iso20022-base",
    "MXV033": "iso20022-base",
    "MXV034": "iso20022-base",
    "MXV035": "iso20022-base",
    "MXV036": "iso20022-base",
    "MXV037": "mxscope-business-rules",   # accounting equation
    "MXV038": "mxscope-business-rules",
    "MXV039": "epc-sct-2025-v1.2",
    "MXV040": "epc-sct-2025-v1.2",
    "MXV041": "epc-sct-2025-v1.2",
    "MXV042": "epc-sct-2025-v1.2",
    "MXV043": "epc-sct-inst-2025-v1.2",
    "MXV044": "swift-cbpr-plus",
    "MXV045": "swift-cbpr-plus",
    "MXV046": "swift-cbpr-plus",
    "MXV047": "epc-address-guidance",
    "MXV048": "iso20022-base",            # ISO 3166-1 alpha-2
    "MXV049": "epc-address-guidance",
    "MXV050": "epc-address-guidance",
    "MXV051": "epc-address-guidance",
    "MXV052": "swift-cbpr-plus",
    "MXV053": "swift-cbpr-plus",
    "MXV054": "mxscope-business-rules",
    "MXV055": "mxscope-business-rules",
    "MXV056": "mxscope-business-rules",
    "MXV057": "mxscope-business-rules",
    "MXV058": "iso20022-base",
    "MXV059": "epc-sdd-2025-v1.2",
    "MXV060": "epc-sdd-2025-v1.2",
    "MXV061": "iso20022-base",
    "MXV062": "mxscope-business-rules",
    "MXV063": "mxscope-business-rules",
    "MXV064": "mxscope-business-rules",
    "MXV065": "mxscope-business-rules",
}


def _r(rule_id, severity, title, description, remediation, applies_to="all"):
    return Rule(
        rule_id, severity, title, description, remediation, applies_to,
        source=_SOURCES[rule_id],
    )


E, W = Severity.ERROR, Severity.WARNING

RULES: tuple[Rule, ...] = (
    _r("MXV001", E, "XML is well-formed",
       "The input parses as a single XML document.",
       "Fix the XML syntax error at the reported line/column and resend."),
    _r("MXV002", E, "No DOCTYPE or ENTITY declarations",
       "DOCTYPE/ENTITY declarations are rejected before parsing to prevent "
       "XXE and entity-expansion (billion-laughs) attacks. ISO 20022 "
       "messages never need a DTD.",
       "Remove the DOCTYPE declaration; send plain XML without entities."),
    _r("MXV003", E, "Supported message type and version",
       "The root namespace identifies a supported message definition "
       "(pain.001.001.09, pain.002.001.10, pain.008.001.08, "
       "pacs.002.001.10, pacs.004.001.10, pacs.008.001.08, "
       "pacs.009.001.08, pacs.028.001.03, camt.052.001.08, "
       "camt.053.001.08 or camt.054.001.08).",
       "Send a supported message version, or extend SUPPORTED_MESSAGES "
       "with tests before accepting a new one."),
    _r("MXV004", E, "Group header MsgId present, max 35 characters",
       "GrpHdr/MsgId is present, non-empty and at most 35 characters "
       "(Max35Text). It is the sender's unique message reference.",
       "Set GrpHdr/MsgId to a unique reference of 1–35 characters."),
    _r("MXV005", E, "CreDtTm present and parseable",
       "GrpHdr/CreDtTm is present and a valid ISO 8601 date-time.",
       "Set GrpHdr/CreDtTm to e.g. 2026-12-21T09:30:00+01:00."),
    _r("MXV006", W, "CreDtTm is not in the future",
       "GrpHdr/CreDtTm is not more than 5 minutes ahead of the "
       "validator's clock (tolerance for sender clock skew). Warning, "
       "not error, because the sender's clock may legitimately differ.",
       "Check the sending system's clock and timezone offset."),
    _r("MXV007", E, "NbOfTxs matches the transaction count",
       "GrpHdr/NbOfTxs is a positive integer equal to the number of "
       "CdtTrfTxInf elements in the message.",
       "Set NbOfTxs to the actual number of transactions.",
       applies_to="pain.001,pain.008,pacs.004,pacs.008,pacs.009"),
    _r("MXV008", E, "CtrlSum equals the sum of amounts",
       "When GrpHdr/CtrlSum is present it equals the sum of instructed "
       "(pain.001) / interbank settlement (pacs.008) amounts, compared "
       "exactly with Decimal arithmetic.",
       "Recompute CtrlSum from the transaction amounts, or omit it."),
    _r("MXV009", E, "Amount present and greater than zero",
       "Each transaction amount (InstdAmt / IntrBkSttlmAmt) is present, "
       "numeric and > 0.",
       "Set a positive amount for every transaction."),
    _r("MXV010", E, "Amount decimal places fit the currency",
       "The amount has no more decimal places than the currency's "
       "minor-unit exponent (EUR/USD 2, JPY/KRW 0, KWD/BHD/OMR 3).",
       "Round the amount to the currency's decimal places."),
    _r("MXV011", E, "Currency code format",
       "The Ccy attribute is a three-letter upper-case code.",
       "Use an ISO 4217 alphabetic code, e.g. EUR."),
    _r("MXV012", W, "Currency is in the known subset",
       "The currency is in this tool's documented ISO 4217 subset. "
       "Warning only: a real currency outside the subset is not an error.",
       "Verify the code; if it is a genuine ISO 4217 currency, extend "
       "the subset in reference.py."),
    _r("MXV013", E, "Debtor name present, max 140 characters",
       "Dbtr/Nm is present, non-empty and at most 140 characters.",
       "Provide the debtor's name (max 140 characters).",
       applies_to="pain.001,pain.008,pacs.008"),
    _r("MXV014", E, "Creditor name present, max 140 characters",
       "Cdtr/Nm is present, non-empty and at most 140 characters.",
       "Provide the creditor's name (max 140 characters).",
       applies_to="pain.001,pain.008,pacs.008"),
    _r("MXV015", E, "IBAN format and country length",
       "Each IBAN matches the ISO 13616 format and, for countries in "
       "the documented subset, the registry length for that country.",
       "Correct the IBAN; check country code and total length."),
    _r("MXV016", E, "IBAN mod-97 checksum",
       "Each IBAN passes the ISO 13616 mod-97 check (remainder 1).",
       "Re-check the IBAN digits; the check digits do not match."),
    _r("MXV017", E, "BIC format",
       "Each BICFI present matches ISO 9362 format: 4-letter institution, "
       "2-letter country, 2-character location, optional 3-char branch.",
       "Correct the BIC, e.g. DEUTDEFF or DEUTDEFF500."),
    _r("MXV018", E, "Charge bearer is a valid code",
       "ChrgBr, when present, is one of DEBT, CRED, SHAR, SLEV.",
       "Use DEBT, CRED, SHAR or SLEV."),
    _r("MXV019", E, "Requested execution date present and parseable",
       "Each PmtInf has ReqdExctnDt (Dt or DtTm) with a valid date.",
       "Set ReqdExctnDt/Dt to e.g. 2027-01-15.",
       applies_to="pain.001"),
    _r("MXV020", W, "Requested execution date is not in the past",
       "ReqdExctnDt is today or later. Warning, not error: a past date "
       "is typically executed immediately rather than rejected, but it "
       "usually signals a stale instruction.",
       "Confirm the execution date, or move it to a future business day.",
       applies_to="pain.001"),
    _r("MXV021", E, "EndToEndId unique within the message",
       "No EndToEndId value repeats within one message (the literal "
       "NOTPROVIDED is exempt, as senders use it when no reference exists).",
       "Give each transaction a distinct EndToEndId."),
    _r("MXV022", E, "UETR is a valid UUID",
       "PmtId/UETR, when present, is a hyphenated UUID (gpi tracking).",
       "Generate a fresh UUID for the UETR.",
       applies_to="pacs.004,pacs.008,pacs.009,pacs.028"),
    _r("MXV023", E, "Remittance information length",
       "Each RmtInf/Ustrd entry is at most 140 characters.",
       "Shorten the unstructured remittance text to 140 characters."),
    _r("MXV024", E, "EndToEndId present, max 35 characters",
       "PmtId/EndToEndId is present, non-empty and at most 35 characters.",
       "Set EndToEndId (or NOTPROVIDED) for every transaction.",
       applies_to="pain.001,pain.008,pacs.008,pacs.009"),
    # -- Status reports (pacs.002 / pain.002) ---------------------------
    _r("MXV025", E, "Status code is a known code",
       "GrpSts / PmtInfSts / TxSts, when present, is in the documented "
       "status-code subset (ACCP, ACSC, ACSP, ACTC, PART, PDNG, RCVD, "
       "RJCT). A receiver cannot act on a status it does not recognise.",
       "Use a recognised status code; see docs/rules.md for the subset.",
       applies_to="pacs.002,pain.002"),
    _r("MXV026", E, "Rejected status carries a reason",
       "Any status of RJCT (group, payment-information or transaction "
       "level) carries StsRsnInf/Rsn/Cd. A rejection without a reason "
       "code cannot be repaired or explained to the customer.",
       "Add StsRsnInf with a reason code, e.g. AC01 (incorrect account "
       "number) or MD07.",
       applies_to="pacs.002,pain.002"),
    _r("MXV027", E, "Status report references the original message",
       "OrgnlGrpInfAndSts carries both OrgnlMsgId and OrgnlMsgNmId, so "
       "the status can be matched to the message it reports on.",
       "Set OrgnlMsgId and OrgnlMsgNmId (e.g. pacs.008.001.08) from "
       "the original message.",
       applies_to="pacs.002,pain.002"),
    _r("MXV028", E, "Transaction status references the original transaction",
       "Each TxInfAndSts carries OrgnlEndToEndId, the end-to-end "
       "reference of the transaction being reported on.",
       "Copy OrgnlEndToEndId from the original transaction.",
       applies_to="pacs.002,pain.002"),
    # -- FI credit transfer / cover (pacs.009) --------------------------
    _r("MXV029", E, "Instructing and instructed agent BICs present",
       "Each pacs.009 transaction identifies InstgAgt and InstdAgt by "
       "BICFI; an FI-to-FI transfer without both agents cannot be routed.",
       "Provide InstgAgt and InstdAgt BICFIs (format checked by MXV017).",
       applies_to="pacs.009"),
    _r("MXV030", E, "Cover payment carries underlying debtor and creditor",
       "A pacs.009 COV (UndrlygCstmrCdtTrf present) names the underlying "
       "customer debtor and creditor; the cover exists to fund that "
       "customer payment, and screening needs both names. A pacs.009 "
       "without an underlying transfer is a core FI transfer, reported "
       "as variant \"core\", and this rule does not apply.",
       "Populate UndrlygCstmrCdtTrf/Dbtr/Nm and Cdtr/Nm.",
       applies_to="pacs.009"),
    # -- Statements and notifications (camt.053 / camt.054) -------------
    _r("MXV031", E, "Account identification present",
       "Each statement/notification identifies its account (Acct/Id, "
       "IBAN or other identification). An IBAN, when used, is validated "
       "by MXV015/MXV016.",
       "Provide Acct/Id/IBAN (preferred) or Acct/Id/Othr/Id.",
       applies_to="camt.052,camt.053,camt.054"),
    _r("MXV032", E, "Statement/notification ID present",
       "Each Stmt (camt.053) / Ntfctn (camt.054) carries an Id so it "
       "can be referenced, sequenced and de-duplicated.",
       "Set the statement/notification Id.",
       applies_to="camt.052,camt.053,camt.054"),
    _r("MXV033", E, "Balance type code is a known code",
       "Bal/Tp/CdOrPrtry/Cd is in the documented balance-type subset "
       "(OPBD, CLBD, ITBD, ITAV, CLAV, FWAV, PRCD, XPCD).",
       "Use a recognised balance type code, e.g. OPBD or CLBD.",
       applies_to="camt.052,camt.053,camt.054"),
    _r("MXV034", E, "Credit/debit indicator is CRDT or DBIT",
       "Every CdtDbtInd on entries and balances is CRDT or DBIT; the "
       "sign of every amount in a statement hangs off this code.",
       "Set CdtDbtInd to CRDT (credit) or DBIT (debit).",
       applies_to="camt.052,camt.053,camt.054"),
    _r("MXV035", E, "Entry amount present and greater than zero",
       "Each Ntry/Amt is present, numeric and > 0; direction comes "
       "from CdtDbtInd, never from a negative amount.",
       "Set a positive entry amount and the correct CdtDbtInd.",
       applies_to="camt.052,camt.053,camt.054"),
    _r("MXV036", E, "Booking date is parseable",
       "Ntry/BookgDt (Dt or DtTm), when present, is a valid ISO date. "
       "Absence is not judged: booking date is optional in the "
       "definitions, an unparseable one is never legitimate.",
       "Set BookgDt/Dt to e.g. 2026-12-20.",
       applies_to="camt.052,camt.053,camt.054"),
    _r("MXV037", E, "Statement balances reconcile (accounting equation)",
       "When a camt.053 statement carries OPBD and CLBD balances and "
       "entries in one currency: signed CLBD = signed OPBD + credits "
       "− debits, exactly, with Decimal arithmetic. Signs come from "
       "CdtDbtInd on balances and entries alike (a DBIT opening "
       "balance is an overdraft).",
       "Recompute the closing balance from opening balance and entries; "
       "a break means a missing or duplicated entry.",
       applies_to="camt.053"),
    _r("MXV038", E, "Entry count matches transaction summary",
       "TxsSummry/TtlNtries/NbOfNtries, when present, equals the "
       "number of Ntry elements in the statement.",
       "Set NbOfNtries to the actual entry count, or omit the summary.",
       applies_to="camt.052,camt.053"),
    # -- Scheme profile overlays (see ADR 0004) -------------------------
    _r("MXV039", E, "SEPA profile: currency is EUR",
       "Under the sepa / sepa-instant profiles every transaction amount "
       "is in EUR; SEPA schemes settle in euro only.",
       "Convert the payment to EUR or validate under the correct profile.",
       applies_to="profile:sepa,sepa-instant (pain.001,pain.008,pacs.004,pacs.008,pacs.009)"),
    _r("MXV040", E, "SEPA profile: charges are SLEV",
       "Under the sepa / sepa-instant profiles ChrgBr, when present, is "
       "SLEV (charges follow service level; the SEPA rulebooks mandate "
       "shared/SLEV charging, never DEBT/CRED/SHAR).",
       "Set ChrgBr to SLEV.",
       applies_to="profile:sepa,sepa-instant (pain.001,pain.008,pacs.004,pacs.008,pacs.009)"),
    _r("MXV041", E, "SEPA profile: accounts are IBAN-identified",
       "Under the sepa / sepa-instant profiles debtor and creditor "
       "accounts are identified by IBAN; other identification (Othr) "
       "is not routable in SEPA.",
       "Replace Othr account identification with the account IBAN.",
       applies_to="profile:sepa,sepa-instant (pain.001,pain.008,pacs.008)"),
    _r("MXV042", W, "SEPA profile: service level SEPA present",
       "Under the sepa profile, PmtTpInf/SvcLvl/Cd = SEPA is expected; "
       "its absence is a warning because some channels imply SEPA by "
       "context rather than stating it.",
       "Add SvcLvl/Cd = SEPA, or confirm the channel implies it.",
       applies_to="profile:sepa (pain.001,pacs.008)"),
    _r("MXV043", E, "SEPA Instant profile: instant instrument present",
       "Under the sepa-instant profile the message declares instant "
       "processing: LclInstrm/Cd = INST or SvcLvl/Cd = INST. Without "
       "it the payment is not an SCT Inst payment, whatever the sender "
       "intended.",
       "Add LclInstrm/Cd = INST (and SvcLvl/Cd = SEPA).",
       applies_to="profile:sepa-instant (pain.001,pacs.008)"),
    _r("MXV044", E, "Cross-border profile: UETR present on pacs.008",
       "Under the cross-border profile every pacs.008 transaction "
       "carries a UETR (SWIFT gpi tracking reference); format is "
       "checked by MXV022.",
       "Generate a UETR UUID per transaction.",
       applies_to="profile:cross-border (pacs.008)"),
    _r("MXV045", E, "Cross-border profile: agent BICs present",
       "Under the cross-border profile debtor and creditor agents are "
       "identified by BICFI; correspondent routing and screening need "
       "both ends named.",
       "Provide DbtrAgt and CdtrAgt BICFIs.",
       applies_to="profile:cross-border (pacs.008)"),
    _r("MXV046", E, "Cross-border profile: charges are not SLEV",
       "Under the cross-border profile ChrgBr is not SLEV; SLEV is a "
       "SEPA service-level convention and is meaningless (and rejected) "
       "in correspondent banking, where DEBT/CRED/SHAR apply.",
       "Use DEBT, CRED or SHAR for cross-border charges.",
       applies_to="profile:cross-border (pain.001,pacs.004,pacs.008,pacs.009)"),
    # -- Postal addresses (EPC153-22 / CBPR+ address guidance) ----------
    _r("MXV047", E, "Structured/hybrid address carries town and country",
       "A postal address that uses structured elements (fully structured: "
       "TwnNm + Ctry, no AdrLine; hybrid: TwnNm + Ctry plus AdrLine) "
       "carries both TwnNm and Ctry. Those two elements are the mandatory "
       "core that makes an address structured or hybrid rather than "
       "unstructured free text.",
       "Add PstlAdr/TwnNm and PstlAdr/Ctry, or send a fully unstructured "
       "address (AdrLine only) where the scheme still accepts it.",
       applies_to="pain.001,pain.008,pacs.004,pacs.008,pacs.009"),
    _r("MXV048", E, "Address country is an ISO 3166-1 alpha-2 code",
       "PstlAdr/Ctry, when present, is a two-letter upper-case ISO "
       "3166-1 alpha-2 country code (e.g. DE, NL, FR).",
       "Use the alpha-2 country code, e.g. DE not DEU or Germany.",
       applies_to="pain.001,pain.008,pacs.004,pacs.008,pacs.009"),
    _r("MXV049", E, "Hybrid address line limits",
       "A hybrid address (TwnNm + Ctry + AdrLine, available since "
       "Nov 2025) carries at most 2 AdrLine elements of at most 70 "
       "characters each. More lines, or longer lines, are neither hybrid "
       "nor structured and will be rejected or truncated downstream.",
       "Keep at most 2 AdrLine entries of 70 characters; move town and "
       "country into TwnNm/Ctry.",
       applies_to="pain.001,pain.008,pacs.004,pacs.008,pacs.009"),
    _r("MXV050", W, "Fully unstructured address under a scheme profile",
       "Under the sepa / sepa-instant / cross-border profiles, a fully "
       "unstructured postal address (AdrLine only, no TwnNm/Ctry) earns "
       "a warning. Removal of unstructured addresses was planned for "
       "14 Nov 2026 (SWIFT CBPR+) / 15 Nov 2026 (EPC) but has been "
       "deferred with no new end date as of Dec 2026, so it is still "
       "accepted — hence warning, not error. It will not stay that way.",
       "Migrate to a hybrid address (TwnNm + Ctry + up to 2 AdrLine) "
       "or a fully structured address before a new removal date lands.",
       applies_to="profile:sepa,sepa-instant,cross-border "
                  "(pain.001,pain.008,pacs.004,pacs.008,pacs.009)"),
    _r("MXV051", W, "Town name duplicated in address lines",
       "The TwnNm value does not also appear verbatim inside an AdrLine "
       "of the same address. Duplication is the classic hybrid-migration "
       "leftover: the town was copied into the structured element but "
       "never removed from the free text, and screening/address "
       "matching then sees it twice.",
       "Remove the town name from AdrLine; it belongs in TwnNm only.",
       applies_to="pain.001,pain.008,pacs.004,pacs.008,pacs.009"),
    # -- CBPR+ tightening (cross-border profile) ------------------------
    _r("MXV052", E, "CBPR+ profile: one transaction per message",
       "Under the cross-border (SWIFT CBPR+) profile, pacs.008, "
       "pacs.009, pacs.002, pacs.004 and pacs.028 carry exactly one "
       "transaction. CBPR+ is a "
       "single-transaction usage guideline: batching belongs to "
       "domestic/SEPA clearing, not correspondent chains.",
       "Split the message so each message carries one transaction.",
       applies_to="profile:cross-border "
                  "(pacs.002,pacs.004,pacs.008,pacs.009,pacs.028)"),
    _r("MXV053", E, "CBPR+ profile: UETR is lower-case UUIDv4",
       "Under the cross-border (SWIFT CBPR+) profile, a UETR is a "
       "lower-case UUID version 4 (version nibble 4, variant 8/9/a/b), "
       "unchanged across hops. Upper-case or non-v4 UUIDs break gpi "
       "tracking matching even though they parse as UUIDs (MXV022).",
       "Regenerate the UETR as a lower-case UUIDv4 and keep it "
       "identical on every leg.",
       applies_to="profile:cross-border (pacs.004,pacs.008,pacs.009)"),
    # -- Payment return (pacs.004) --------------------------------------
    _r("MXV054", E, "Return references the original message",
       "Each pacs.004 TxInf carries OrgnlGrpInf with OrgnlMsgId and "
       "OrgnlMsgNmId, so the return can be matched to the payment it "
       "undoes. A return that cannot be matched cannot be applied.",
       "Copy OrgnlMsgId and OrgnlMsgNmId (e.g. pacs.008.001.08) from "
       "the original payment message.",
       applies_to="pacs.004"),
    _r("MXV055", E, "Return carries a reason code",
       "Each pacs.004 TxInf carries RtrRsnInf/Rsn/Cd (e.g. AC04 closed "
       "account, AC01 incorrect account number, MD07 deceased). The "
       "reason drives what the debtor bank tells its customer and "
       "whether repair is possible.",
       "Add RtrRsnInf with the return reason code.",
       applies_to="pacs.004"),
    _r("MXV056", E, "Returned amount does not exceed the original",
       "RtrdIntrBkSttlmAmt is no greater than OrgnlIntrBkSttlmAmt when "
       "both are present and in the same currency (charges may make a "
       "return smaller, never larger), compared exactly with Decimal.",
       "Return at most the original interbank settlement amount; "
       "deduct charges via ChrgsInf, do not inflate the return.",
       applies_to="pacs.004"),
    _r("MXV057", E, "Return references the original transaction",
       "Each pacs.004 TxInf carries OrgnlEndToEndId or OrgnlTxId (or "
       "both), identifying the original transaction being returned.",
       "Copy OrgnlEndToEndId and/or OrgnlTxId from the original "
       "transaction.",
       applies_to="pacs.004"),
    # -- Direct debit initiation (pain.008) -----------------------------
    _r("MXV058", E, "Direct debit payment method and sequence type",
       "Each pain.008 PmtInf declares PmtMtd = DD and a PmtTpInf/SeqTp "
       "in the documented subset (FRST, RCUR, FNAL, OOFF). Sequence "
       "type tells the debtor bank where this collection sits in the "
       "mandate's life; a wrong FRST/RCUR is a classic reject reason.",
       "Set PmtMtd to DD and SeqTp to FRST, RCUR, FNAL or OOFF.",
       applies_to="pain.008"),
    _r("MXV059", E, "Mandate reference and signature date present",
       "Each pain.008 transaction carries DrctDbtTx/MndtRltdInf/MndtId "
       "(the unique mandate reference) and DtOfSgntr, parseable and "
       "not in the future. A collection without a mandate reference "
       "cannot be checked against the mandate the debtor signed.",
       "Provide MndtId and the mandate signature date.",
       applies_to="pain.008"),
    _r("MXV060", E, "Creditor scheme identification present",
       "Each pain.008 PmtInf carries CdtrSchmeId with an identification "
       "(the SEPA creditor identifier). Together with MndtId it is the "
       "key the debtor bank uses to find and police the mandate.",
       "Provide CdtrSchmeId/Id (SEPA creditor identifier).",
       applies_to="pain.008"),
    _r("MXV061", E, "Requested collection date present and parseable",
       "Each pain.008 PmtInf has ReqdColltnDt with a valid date — the "
       "due date the debtor was pre-notified of.",
       "Set ReqdColltnDt to e.g. 2027-01-15.",
       applies_to="pain.008"),
    _r("MXV062", W, "Requested collection date is not in the past",
       "ReqdColltnDt is today or later. Warning, not error: a past due "
       "date is typically collected immediately or rejected depending "
       "on the channel, but it usually signals a stale file.",
       "Confirm the collection date, or move it to a future business "
       "day (mind scheme presentation timelines).",
       applies_to="pain.008"),
    # -- Payment status request (pacs.028) ------------------------------
    _r("MXV063", E, "Status request references the original message",
       "Each pacs.028 TxInf carries OrgnlGrpInf with OrgnlMsgId and "
       "OrgnlMsgNmId, so the bank being asked can find the payment "
       "whose status is requested.",
       "Copy OrgnlMsgId and OrgnlMsgNmId from the original payment "
       "message.",
       applies_to="pacs.028"),
    _r("MXV064", E, "Status request references the original transaction",
       "Each pacs.028 TxInf carries at least one transaction-level "
       "reference: OrgnlEndToEndId, OrgnlTxId or OrgnlUETR. A request "
       "naming only the original message asks about everything and "
       "therefore nothing actionable.",
       "Add OrgnlEndToEndId, OrgnlTxId or OrgnlUETR for the "
       "transaction in question.",
       applies_to="pacs.028"),
    # -- Interim account report (camt.052) ------------------------------
    _r("MXV065", W, "Interim report carries interim balances",
       "A camt.052 intraday report is expected to carry interim "
       "balances (ITBD/ITAV); OPBD/CLBD are end-of-day statement "
       "(camt.053) balances. Warning, not error: some banks reuse "
       "statement balance types intraday, but a consumer reconciling "
       "on CLBD from an interim report will break.",
       "Use ITBD/ITAV in camt.052, or send camt.053 for final "
       "balances.",
       applies_to="camt.052"),
)

RULES_BY_ID: dict[str, Rule] = {rule.rule_id: rule for rule in RULES}

# Rules enforced by the parsing pipeline itself, before a message model
# exists to run checks against.  All other rules have a check function
# in validator.RULE_CHECKS; a test enforces that split.
PIPELINE_RULE_IDS: frozenset[str] = frozenset({"MXV001", "MXV002", "MXV003"})