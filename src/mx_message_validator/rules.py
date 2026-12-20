"""The rule catalogue, as data.

Every rule the validator can report is declared here exactly once, with
a stable ID that never changes meaning (see docs/adr/0002).  Check
functions live in ``validator.py`` and are keyed by these IDs; a test
asserts the catalogue, the checks and ``docs/rules.md`` stay in sync.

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
    applies_to: str  # "all", "pain.001", "pacs.008"


def _r(rule_id, severity, title, description, remediation, applies_to="all"):
    return Rule(rule_id, severity, title, description, remediation, applies_to)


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
       "(pain.001.001.09 or pacs.008.001.08 in v1).",
       "Send a supported message version, or extend SUPPORTED_MESSAGES "
       "with tests before accepting a new one."),
    _r("MXV004", E, "Group header MsgId present, max 35 characters",
       "GrpHdr/MsgId is present, non-empty and at most 35 characters "
       "(Max35Text). It is the sender's unique message reference.",
       "Set GrpHdr/MsgId to a unique reference of 1-35 characters."),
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
       "Set NbOfTxs to the actual number of transactions."),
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
       "Provide the debtor's name (max 140 characters)."),
    _r("MXV014", E, "Creditor name present, max 140 characters",
       "Cdtr/Nm is present, non-empty and at most 140 characters.",
       "Provide the creditor's name (max 140 characters)."),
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
       applies_to="pacs.008"),
    _r("MXV023", E, "Remittance information length",
       "Each RmtInf/Ustrd entry is at most 140 characters.",
       "Shorten the unstructured remittance text to 140 characters."),
    _r("MXV024", E, "EndToEndId present, max 35 characters",
       "PmtId/EndToEndId is present, non-empty and at most 35 characters.",
       "Set EndToEndId (or NOTPROVIDED) for every transaction."),
)

RULES_BY_ID: dict[str, Rule] = {rule.rule_id: rule for rule in RULES}

# Rules enforced by the parsing pipeline itself, before a message model
# exists to run checks against.  All other rules have a check function
# in validator.RULE_CHECKS; a test enforces that split.
PIPELINE_RULE_IDS: frozenset[str] = frozenset({"MXV001", "MXV002", "MXV003"})
