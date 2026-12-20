"""Validation engine: parse safely, build a message model, run rules.

Pipeline: size/DOCTYPE guard -> XML parse -> namespace recognition ->
extract a message-type-neutral model -> run the rule checks keyed by
the catalogue in ``rules.py``.  A malformed or unsupported message is a
* finding*, never an exception; exceptions are reserved for programmer
error.  The clock is injectable so date rules are deterministically
testable.
"""

from __future__ import annotations

import re
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable, Iterable, Iterator

from . import iban as iban_mod
from .models import Finding, ValidationResult
from .reference import CHARGE_BEARERS, CURRENCY_EXPONENTS, SUPPORTED_MESSAGES
from .rules import RULES_BY_ID

MAX_MESSAGE_BYTES = 5 * 1024 * 1024  # 5 MiB; real MX messages are far smaller
_FUTURE_TOLERANCE = timedelta(minutes=5)
_DOCTYPE_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_BIC_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")


def _finding(rule_id: str, location: str, message: str) -> Finding:
    rule = RULES_BY_ID[rule_id]
    return Finding(rule_id, rule.severity, location, message, rule.remediation)


# --------------------------------------------------------------------------
# Message model
# --------------------------------------------------------------------------

@dataclass
class Field:
    """An extracted element value plus where it was found."""

    value: str | None
    location: str
    currency: str | None = None  # Ccy attribute, for amount fields


@dataclass
class Transaction:
    end_to_end_id: Field
    amount: Field
    debtor_name: Field
    creditor_name: Field
    ibans: list[Field] = field(default_factory=list)
    bics: list[Field] = field(default_factory=list)
    charge_bearers: list[Field] = field(default_factory=list)
    remittance: list[Field] = field(default_factory=list)
    uetr: Field | None = None


@dataclass
class Message:
    message_type: str
    family: str  # "pain.001" or "pacs.008"
    msg_id: Field
    creation: Field
    nb_of_txs: Field
    ctrl_sum: Field | None
    transactions: list[Transaction]
    # pain.001 only: one requested execution date per PmtInf
    execution_dates: list[Field] = field(default_factory=list)
    # charge bearers that sit at PmtInf level (pain.001)
    extra_charge_bearers: list[Field] = field(default_factory=list)
    extra_bics: list[Field] = field(default_factory=list)


class _Locator:
    """Builds XPath-ish locations like /Document/.../CdtTrfTxInf[2]/Cdtr/Nm."""

    def __init__(self, root: ET.Element) -> None:
        self._parent = {child: parent for parent in root.iter() for child in parent}

    @staticmethod
    def _local(tag: str) -> str:
        return tag.rpartition("}")[2]

    def path(self, element: ET.Element | None, fallback: str) -> str:
        if element is None:
            return fallback
        parts: list[str] = []
        node: ET.Element | None = element
        while node is not None:
            name = self._local(node.tag)
            parent = self._parent.get(node)
            if parent is not None:
                siblings = [c for c in parent if self._local(c.tag) == name]
                if len(siblings) > 1:
                    name = f"{name}[{siblings.index(node) + 1}]"
            parts.append(name)
            node = parent
        return "/" + "/".join(reversed(parts))


def _text(element: ET.Element | None) -> str | None:
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value or None


class _Extractor:
    """Namespace-aware element access for one parsed document."""

    def __init__(self, root: ET.Element, namespace: str) -> None:
        self.root = root
        self.ns = {"m": namespace}
        self.locator = _Locator(root)

    def find(self, parent: ET.Element, path: str) -> ET.Element | None:
        return parent.find(path, self.ns)

    def findall(self, parent: ET.Element, path: str) -> list[ET.Element]:
        return parent.findall(path, self.ns)

    def field(
        self, parent: ET.Element, path: str, fallback: str
    ) -> Field:
        element = self.find(parent, path)
        return Field(_text(element), self.locator.path(element, fallback))

    def fields(
        self, parent: ET.Element, path: str, fallback: str
    ) -> list[Field]:
        return [
            Field(_text(el), self.locator.path(el, fallback))
            for el in self.findall(parent, path)
        ]

    def amount_field(
        self, parent: ET.Element, path: str, fallback: str
    ) -> Field:
        element = self.find(parent, path)
        currency = element.get("Ccy") if element is not None else None
        return Field(
            _text(element), self.locator.path(element, fallback), currency
        )


def _extract_pain001(ex: _Extractor, body: ET.Element) -> Message:
    base = "/Document/CstmrCdtTrfInitn"
    grp = ex.find(body, "m:GrpHdr")
    grp = grp if grp is not None else body
    transactions: list[Transaction] = []
    execution_dates: list[Field] = []
    extra_chrg: list[Field] = []
    extra_bics: list[Field] = []
    for pmt_inf in ex.findall(body, "m:PmtInf"):
        # ReqdExctnDt carries either Dt (pain.001.001.09) or DtTm.
        dt = ex.field(pmt_inf, "m:ReqdExctnDt/m:Dt", f"{base}/PmtInf/ReqdExctnDt/Dt")
        if dt.value is None:
            dt = ex.field(
                pmt_inf, "m:ReqdExctnDt/m:DtTm", f"{base}/PmtInf/ReqdExctnDt/Dt"
            )
        execution_dates.append(dt)
        extra_chrg += ex.fields(pmt_inf, "m:ChrgBr", f"{base}/PmtInf/ChrgBr")
        extra_bics += ex.fields(
            pmt_inf, "m:DbtrAgt/m:FinInstnId/m:BICFI", f"{base}/PmtInf/DbtrAgt"
        )
        debtor_name = ex.field(pmt_inf, "m:Dbtr/m:Nm", f"{base}/PmtInf/Dbtr/Nm")
        debtor_iban = ex.fields(
            pmt_inf, "m:DbtrAcct/m:Id/m:IBAN", f"{base}/PmtInf/DbtrAcct/Id/IBAN"
        )
        for tx in ex.findall(pmt_inf, "m:CdtTrfTxInf"):
            transactions.append(
                Transaction(
                    end_to_end_id=ex.field(
                        tx, "m:PmtId/m:EndToEndId",
                        f"{base}/PmtInf/CdtTrfTxInf/PmtId/EndToEndId",
                    ),
                    amount=ex.amount_field(
                        tx, "m:Amt/m:InstdAmt",
                        f"{base}/PmtInf/CdtTrfTxInf/Amt/InstdAmt",
                    ),
                    debtor_name=debtor_name,
                    creditor_name=ex.field(
                        tx, "m:Cdtr/m:Nm", f"{base}/PmtInf/CdtTrfTxInf/Cdtr/Nm"
                    ),
                    ibans=debtor_iban
                    + ex.fields(
                        tx, "m:CdtrAcct/m:Id/m:IBAN",
                        f"{base}/PmtInf/CdtTrfTxInf/CdtrAcct/Id/IBAN",
                    ),
                    bics=ex.fields(
                        tx, "m:CdtrAgt/m:FinInstnId/m:BICFI",
                        f"{base}/PmtInf/CdtTrfTxInf/CdtrAgt",
                    ),
                    charge_bearers=ex.fields(
                        tx, "m:ChrgBr", f"{base}/PmtInf/CdtTrfTxInf/ChrgBr"
                    ),
                    remittance=ex.fields(
                        tx, "m:RmtInf/m:Ustrd",
                        f"{base}/PmtInf/CdtTrfTxInf/RmtInf/Ustrd",
                    ),
                )
            )
    ctrl = ex.field(grp, "m:CtrlSum", f"{base}/GrpHdr/CtrlSum")
    return Message(
        message_type="pain.001.001.09",
        family="pain.001",
        msg_id=ex.field(grp, "m:MsgId", f"{base}/GrpHdr/MsgId"),
        creation=ex.field(grp, "m:CreDtTm", f"{base}/GrpHdr/CreDtTm"),
        nb_of_txs=ex.field(grp, "m:NbOfTxs", f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=ctrl if ctrl.value is not None else None,
        transactions=transactions,
        execution_dates=execution_dates,
        extra_charge_bearers=extra_chrg,
        extra_bics=extra_bics,
    )


def _extract_pacs008(ex: _Extractor, body: ET.Element) -> Message:
    base = "/Document/FIToFICstmrCdtTrf"
    grp = ex.find(body, "m:GrpHdr")
    grp = grp if grp is not None else body
    transactions: list[Transaction] = []
    for tx in ex.findall(body, "m:CdtTrfTxInf"):
        uetr = ex.field(
            tx, "m:PmtId/m:UETR", f"{base}/CdtTrfTxInf/PmtId/UETR"
        )
        transactions.append(
            Transaction(
                end_to_end_id=ex.field(
                    tx, "m:PmtId/m:EndToEndId",
                    f"{base}/CdtTrfTxInf/PmtId/EndToEndId",
                ),
                amount=ex.amount_field(
                    tx, "m:IntrBkSttlmAmt", f"{base}/CdtTrfTxInf/IntrBkSttlmAmt"
                ),
                debtor_name=ex.field(
                    tx, "m:Dbtr/m:Nm", f"{base}/CdtTrfTxInf/Dbtr/Nm"
                ),
                creditor_name=ex.field(
                    tx, "m:Cdtr/m:Nm", f"{base}/CdtTrfTxInf/Cdtr/Nm"
                ),
                ibans=ex.fields(
                    tx, "m:DbtrAcct/m:Id/m:IBAN",
                    f"{base}/CdtTrfTxInf/DbtrAcct/Id/IBAN",
                )
                + ex.fields(
                    tx, "m:CdtrAcct/m:Id/m:IBAN",
                    f"{base}/CdtTrfTxInf/CdtrAcct/Id/IBAN",
                ),
                bics=ex.fields(
                    tx, "m:DbtrAgt/m:FinInstnId/m:BICFI",
                    f"{base}/CdtTrfTxInf/DbtrAgt",
                )
                + ex.fields(
                    tx, "m:CdtrAgt/m:FinInstnId/m:BICFI",
                    f"{base}/CdtTrfTxInf/CdtrAgt",
                ),
                charge_bearers=ex.fields(
                    tx, "m:ChrgBr", f"{base}/CdtTrfTxInf/ChrgBr"
                ),
                remittance=ex.fields(
                    tx, "m:RmtInf/m:Ustrd", f"{base}/CdtTrfTxInf/RmtInf/Ustrd"
                ),
                uetr=uetr if uetr.value is not None else None,
            )
        )
    ctrl = ex.field(grp, "m:CtrlSum", f"{base}/GrpHdr/CtrlSum")
    return Message(
        message_type="pacs.008.001.08",
        family="pacs.008",
        msg_id=ex.field(grp, "m:MsgId", f"{base}/GrpHdr/MsgId"),
        creation=ex.field(grp, "m:CreDtTm", f"{base}/GrpHdr/CreDtTm"),
        nb_of_txs=ex.field(grp, "m:NbOfTxs", f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=ctrl if ctrl.value is not None else None,
        transactions=transactions,
    )


# --------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------

def parse_datetime(value: str) -> datetime | None:
    """Parse an ISO 8601 date-time; naive values are assumed UTC."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_date(value: str) -> date | None:
    """Parse an ISO date, or the date part of a date-time."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        parsed = parse_datetime(value)
        return parsed.date() if parsed else None


def parse_amount(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


# --------------------------------------------------------------------------
# Rule checks.  Each takes (message, now) and yields findings.
# --------------------------------------------------------------------------

Check = Callable[[Message, datetime], Iterable[Finding]]


def _check_msg_id(msg: Message, now: datetime) -> Iterator[Finding]:
    value = msg.msg_id.value
    if value is None:
        yield _finding("MXV004", msg.msg_id.location, "GrpHdr/MsgId is missing.")
    elif len(value) > 35:
        yield _finding(
            "MXV004", msg.msg_id.location,
            f"MsgId is {len(value)} characters; maximum is 35.",
        )


def _check_creation_parseable(msg: Message, now: datetime) -> Iterator[Finding]:
    if msg.creation.value is None:
        yield _finding("MXV005", msg.creation.location, "GrpHdr/CreDtTm is missing.")
    elif parse_datetime(msg.creation.value) is None:
        yield _finding(
            "MXV005", msg.creation.location,
            f"CreDtTm {msg.creation.value!r} is not a valid ISO 8601 date-time.",
        )


def _check_creation_not_future(msg: Message, now: datetime) -> Iterator[Finding]:
    if msg.creation.value is None:
        return
    parsed = parse_datetime(msg.creation.value)
    if parsed is not None and parsed > now + _FUTURE_TOLERANCE:
        yield _finding(
            "MXV006", msg.creation.location,
            f"CreDtTm {msg.creation.value} is in the future "
            f"(validator clock: {now.isoformat()}).",
        )


def _check_nb_of_txs(msg: Message, now: datetime) -> Iterator[Finding]:
    value = msg.nb_of_txs.value
    actual = len(msg.transactions)
    if value is None:
        yield _finding("MXV007", msg.nb_of_txs.location, "GrpHdr/NbOfTxs is missing.")
        return
    try:
        declared = int(value)
    except ValueError:
        yield _finding(
            "MXV007", msg.nb_of_txs.location,
            f"NbOfTxs {value!r} is not an integer.",
        )
        return
    if declared != actual:
        yield _finding(
            "MXV007", msg.nb_of_txs.location,
            f"NbOfTxs declares {declared} but the message contains "
            f"{actual} transaction(s).",
        )


def _check_ctrl_sum(msg: Message, now: datetime) -> Iterator[Finding]:
    if msg.ctrl_sum is None or msg.ctrl_sum.value is None:
        return
    declared = parse_amount(msg.ctrl_sum.value)
    if declared is None:
        yield _finding(
            "MXV008", msg.ctrl_sum.location,
            f"CtrlSum {msg.ctrl_sum.value!r} is not numeric.",
        )
        return
    amounts = [parse_amount(tx.amount.value) for tx in msg.transactions]
    if any(amount is None for amount in amounts):
        return  # MXV009 already reports the broken amount; avoid noise.
    total = sum(amounts, Decimal("0"))
    if declared != total:
        yield _finding(
            "MXV008", msg.ctrl_sum.location,
            f"CtrlSum is {declared} but transaction amounts sum to {total}.",
        )


def _check_amount_positive(msg: Message, now: datetime) -> Iterator[Finding]:
    for tx in msg.transactions:
        amount = parse_amount(tx.amount.value)
        if tx.amount.value is None:
            yield _finding("MXV009", tx.amount.location, "Transaction amount is missing.")
        elif amount is None:
            yield _finding(
                "MXV009", tx.amount.location,
                f"Amount {tx.amount.value!r} is not numeric.",
            )
        elif amount <= 0:
            yield _finding(
                "MXV009", tx.amount.location,
                f"Amount {amount} must be greater than zero.",
            )


def _check_amount_decimals(msg: Message, now: datetime) -> Iterator[Finding]:
    for tx in msg.transactions:
        amount = parse_amount(tx.amount.value)
        currency = tx.amount.currency
        if amount is None or currency not in CURRENCY_EXPONENTS:
            continue  # MXV009 / MXV011 / MXV012 cover those cases.
        exponent = CURRENCY_EXPONENTS[currency]
        places = max(0, -amount.as_tuple().exponent)
        if places > exponent:
            yield _finding(
                "MXV010", tx.amount.location,
                f"Amount {amount} has {places} decimal places; "
                f"{currency} allows {exponent}.",
            )


def _check_currency_format(msg: Message, now: datetime) -> Iterator[Finding]:
    for tx in msg.transactions:
        currency = tx.amount.currency
        if currency is None:
            yield _finding(
                "MXV011", tx.amount.location, "Amount has no Ccy attribute."
            )
        elif not _CURRENCY_RE.match(currency):
            yield _finding(
                "MXV011", tx.amount.location,
                f"Currency {currency!r} is not a three-letter upper-case code.",
            )


def _check_currency_known(msg: Message, now: datetime) -> Iterator[Finding]:
    for tx in msg.transactions:
        currency = tx.amount.currency
        if (
            currency is not None
            and _CURRENCY_RE.match(currency)
            and currency not in CURRENCY_EXPONENTS
        ):
            yield _finding(
                "MXV012", tx.amount.location,
                f"Currency {currency} is outside the documented known subset.",
            )


def _check_name(rule_id: str, label: str) -> Check:
    def check(msg: Message, now: datetime) -> Iterator[Finding]:
        seen: set[str] = set()  # pain.001 debtor repeats per transaction
        for tx in msg.transactions:
            fld = tx.debtor_name if label == "Debtor" else tx.creditor_name
            if fld.location in seen:
                continue
            seen.add(fld.location)
            if fld.value is None:
                yield _finding(rule_id, fld.location, f"{label} name is missing.")
            elif len(fld.value) > 140:
                yield _finding(
                    rule_id, fld.location,
                    f"{label} name is {len(fld.value)} characters; maximum is 140.",
                )

    return check


def _all_ibans(msg: Message) -> Iterator[Field]:
    seen: set[str] = set()
    for tx in msg.transactions:
        for fld in tx.ibans:
            if fld.location not in seen:
                seen.add(fld.location)
                yield fld


def _check_iban_format(msg: Message, now: datetime) -> Iterator[Finding]:
    for fld in _all_ibans(msg):
        if fld.value is None:
            continue
        if not iban_mod.has_valid_format(fld.value):
            yield _finding(
                "MXV015", fld.location,
                f"IBAN {fld.value!r} does not match the ISO 13616 format.",
            )
        elif not iban_mod.has_valid_length(fld.value):
            expected = iban_mod.expected_length(fld.value)
            yield _finding(
                "MXV015", fld.location,
                f"IBAN {fld.value!r} has length "
                f"{len(iban_mod.normalise(fld.value))}; "
                f"{fld.value[:2]} IBANs are {expected} characters.",
            )


def _check_iban_checksum(msg: Message, now: datetime) -> Iterator[Finding]:
    for fld in _all_ibans(msg):
        if fld.value is None or not iban_mod.has_valid_format(fld.value):
            continue  # MXV015 covers malformed IBANs.
        if not iban_mod.has_valid_checksum(fld.value):
            yield _finding(
                "MXV016", fld.location,
                f"IBAN {fld.value!r} fails the mod-97 checksum.",
            )


def _all_bics(msg: Message) -> Iterator[Field]:
    yield from msg.extra_bics
    for tx in msg.transactions:
        yield from tx.bics


def _check_bic(msg: Message, now: datetime) -> Iterator[Finding]:
    for fld in _all_bics(msg):
        if fld.value is not None and not _BIC_RE.match(fld.value):
            yield _finding(
                "MXV017", fld.location,
                f"BIC {fld.value!r} does not match ISO 9362 format.",
            )


def _check_charge_bearer(msg: Message, now: datetime) -> Iterator[Finding]:
    fields = list(msg.extra_charge_bearers)
    for tx in msg.transactions:
        fields += tx.charge_bearers
    for fld in fields:
        if fld.value is not None and fld.value not in CHARGE_BEARERS:
            yield _finding(
                "MXV018", fld.location,
                f"Charge bearer {fld.value!r} is not one of "
                "DEBT, CRED, SHAR, SLEV.",
            )


def _check_execution_date_present(
    msg: Message, now: datetime
) -> Iterator[Finding]:
    for fld in msg.execution_dates:
        if fld.value is None:
            yield _finding(
                "MXV019", fld.location, "ReqdExctnDt is missing."
            )
        elif parse_date(fld.value) is None:
            yield _finding(
                "MXV019", fld.location,
                f"ReqdExctnDt {fld.value!r} is not a valid date.",
            )


def _check_execution_date_not_past(
    msg: Message, now: datetime
) -> Iterator[Finding]:
    for fld in msg.execution_dates:
        if fld.value is None:
            continue
        parsed = parse_date(fld.value)
        if parsed is not None and parsed < now.date():
            yield _finding(
                "MXV020", fld.location,
                f"Requested execution date {parsed.isoformat()} is in the "
                f"past (today: {now.date().isoformat()}).",
            )


def _check_duplicate_end_to_end(msg: Message, now: datetime) -> Iterator[Finding]:
    seen: dict[str, str] = {}
    for tx in msg.transactions:
        value = tx.end_to_end_id.value
        if value is None or value == "NOTPROVIDED":
            continue
        if value in seen:
            yield _finding(
                "MXV021", tx.end_to_end_id.location,
                f"EndToEndId {value!r} duplicates the value at {seen[value]}.",
            )
        else:
            seen[value] = tx.end_to_end_id.location


def _check_uetr(msg: Message, now: datetime) -> Iterator[Finding]:
    for tx in msg.transactions:
        if tx.uetr is None or tx.uetr.value is None:
            continue
        try:
            uuid.UUID(tx.uetr.value)
        except (ValueError, AttributeError):
            yield _finding(
                "MXV022", tx.uetr.location,
                f"UETR {tx.uetr.value!r} is not a valid UUID.",
            )


def _check_remittance(msg: Message, now: datetime) -> Iterator[Finding]:
    for tx in msg.transactions:
        for fld in tx.remittance:
            if fld.value is not None and len(fld.value) > 140:
                yield _finding(
                    "MXV023", fld.location,
                    f"Unstructured remittance information is "
                    f"{len(fld.value)} characters; maximum is 140.",
                )


def _check_end_to_end_present(msg: Message, now: datetime) -> Iterator[Finding]:
    for tx in msg.transactions:
        value = tx.end_to_end_id.value
        if value is None:
            yield _finding(
                "MXV024", tx.end_to_end_id.location, "EndToEndId is missing."
            )
        elif len(value) > 35:
            yield _finding(
                "MXV024", tx.end_to_end_id.location,
                f"EndToEndId is {len(value)} characters; maximum is 35.",
            )


RULE_CHECKS: dict[str, Check] = {
    "MXV004": _check_msg_id,
    "MXV005": _check_creation_parseable,
    "MXV006": _check_creation_not_future,
    "MXV007": _check_nb_of_txs,
    "MXV008": _check_ctrl_sum,
    "MXV009": _check_amount_positive,
    "MXV010": _check_amount_decimals,
    "MXV011": _check_currency_format,
    "MXV012": _check_currency_known,
    "MXV013": _check_name("MXV013", "Debtor"),
    "MXV014": _check_name("MXV014", "Creditor"),
    "MXV015": _check_iban_format,
    "MXV016": _check_iban_checksum,
    "MXV017": _check_bic,
    "MXV018": _check_charge_bearer,
    "MXV019": _check_execution_date_present,
    "MXV020": _check_execution_date_not_past,
    "MXV021": _check_duplicate_end_to_end,
    "MXV022": _check_uetr,
    "MXV023": _check_remittance,
    "MXV024": _check_end_to_end_present,
}


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def validate_bytes(
    data: bytes,
    source: str = "<input>",
    *,
    now: datetime | None = None,
    max_bytes: int = MAX_MESSAGE_BYTES,
) -> ValidationResult:
    """Validate one message.  Never raises for bad *input*.

    Raises ValueError only if ``data`` exceeds ``max_bytes`` — that is
    an operational limit the caller (CLI) reports as a usage/IO error,
    not a property of the payment message itself.
    """
    if len(data) > max_bytes:
        raise ValueError(
            f"input is {len(data)} bytes; limit is {max_bytes} bytes"
        )
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    # Security guard before any XML parsing (MXV002).
    if _DOCTYPE_RE.search(data):
        return ValidationResult(
            source, None,
            [_finding("MXV002", "/", "DOCTYPE/ENTITY declarations are not allowed.")],
        )

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        return ValidationResult(
            source, None,
            [_finding("MXV001", "/", f"XML is not well-formed: {exc}")],
        )

    namespace = root.tag[1:].partition("}")[0] if root.tag.startswith("{") else ""
    supported = SUPPORTED_MESSAGES.get(namespace)
    if supported is None or _Locator._local(root.tag) != "Document":
        found = namespace or "(no namespace)"
        return ValidationResult(
            source, None,
            [_finding(
                "MXV003", "/Document",
                f"Unsupported message namespace {found!r}. Supported: "
                + ", ".join(sorted(SUPPORTED_MESSAGES)),
            )],
        )

    message_type, body_name = supported
    extractor = _Extractor(root, namespace)
    body = extractor.find(root, f"m:{body_name}")
    if body is None:
        return ValidationResult(
            source, message_type,
            [_finding(
                "MXV003", "/Document",
                f"Expected /Document/{body_name} for {message_type}.",
            )],
        )

    if message_type.startswith("pain.001"):
        message = _extract_pain001(extractor, body)
    else:
        message = _extract_pacs008(extractor, body)

    findings: list[Finding] = []
    for rule_id in sorted(RULE_CHECKS):
        rule = RULES_BY_ID[rule_id]
        if rule.applies_to not in ("all", message.family):
            continue
        findings.extend(RULE_CHECKS[rule_id](message, now))
    # Stable, readable order: errors first, then warnings, each by rule ID.
    findings.sort(key=lambda f: (f.severity.value != "error", f.rule_id, f.location))
    return ValidationResult(source, message_type, findings)


def validate_text(
    text: str, source: str = "<input>", **kwargs
) -> ValidationResult:
    return validate_bytes(text.encode("utf-8"), source, **kwargs)
