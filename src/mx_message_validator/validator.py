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
from .reference import (
    BALANCE_TYPES,
    CHARGE_BEARERS,
    CREDIT_DEBIT_INDICATORS,
    CURRENCY_EXPONENTS,
    PROFILES,
    SEQUENCE_TYPES,
    STATUS_CODES,
    SUPPORTED_MESSAGES,
)
from .rulebooks import MXSCOPE_VERSION, validated_against
from .rules import RULES_BY_ID

MAX_MESSAGE_BYTES = 5 * 1024 * 1024  # 5 MiB; real MX messages are far smaller
_FUTURE_TOLERANCE = timedelta(minutes=5)
_DOCTYPE_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_BIC_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")


def _finding(rule_id: str, location: str, message: str) -> Finding:
    rule = RULES_BY_ID[rule_id]
    return Finding(
        rule_id, rule.severity, location, message, rule.remediation,
        source=rule.source,
    )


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
    # (kind, field) for debtor/creditor accounts; kind is "IBAN"/"Othr"
    account_ids: list[tuple[str, Field]] = field(default_factory=list)
    debtor_agent_bic: Field | None = None
    creditor_agent_bic: Field | None = None
    # pacs.009 only
    instg_agent_bic: Field | None = None
    instd_agent_bic: Field | None = None
    underlying_debtor_name: Field | None = None
    underlying_creditor_name: Field | None = None
    # pacs.004 / pacs.028 original references
    original_msg_id: Field | None = None
    original_msg_name: Field | None = None
    original_end_to_end_id: Field | None = None
    original_tx_id: Field | None = None
    return_reason: Field | None = None
    original_amount: Field | None = None
    # pain.008 mandate
    mandate_id: Field | None = None
    mandate_date: Field | None = None


@dataclass
class StatusEntry:
    """One GrpSts/PmtInfSts/TxSts with its reason and original reference."""

    status: Field
    reason_code: Field | None = None
    orgnl_end_to_end_id: Field | None = None  # transaction level only


@dataclass
class Balance:
    type_code: Field
    amount: Field
    credit_debit: Field


@dataclass
class Entry:
    amount: Field
    credit_debit: Field
    booking_date: Field


@dataclass
class Statement:
    """One camt.053 Stmt or camt.054 Ntfctn."""

    stmt_id: Field
    account_id: Field  # value may be None; kind says how it was identified
    account_kind: str | None  # "IBAN" | "Othr" | None
    balances: list[Balance] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    declared_entry_count: Field | None = None


@dataclass
class PostalAddress:
    """One PstlAdr, classified structured / hybrid / unstructured.

    Forms (EPC153-22 / CBPR+ address guidance): fully structured =
    TwnNm + Ctry, no AdrLine; hybrid = TwnNm + Ctry + up to 2 AdrLine
    (since Nov 2025); fully unstructured = AdrLine only.  An address
    with structured elements but missing TwnNm/Ctry classifies as
    structured/hybrid-incomplete and is judged by MXV047.
    """

    location: str
    town: Field
    country: Field
    address_lines: list[Field] = field(default_factory=list)
    has_structured_elements: bool = False

    @property
    def form(self) -> str:
        structured_core = (
            self.town.value is not None
            or self.country.value is not None
            or self.has_structured_elements
        )
        if structured_core and self.address_lines:
            return "hybrid"
        if structured_core:
            return "structured"
        if self.address_lines:
            return "unstructured"
        return "empty"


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
    extra_ibans: list[Field] = field(default_factory=list)
    # amounts judged for currency rules but not positivity (camt
    # balances/entries; entry positivity is MXV035)
    extra_amounts: list[Field] = field(default_factory=list)
    # scheme-profile signals
    service_levels: list[Field] = field(default_factory=list)
    local_instruments: list[Field] = field(default_factory=list)
    # status reports
    statuses: list[StatusEntry] = field(default_factory=list)
    original_refs: list[tuple[Field, Field]] = field(default_factory=list)
    # camt statements/notifications
    statements: list[Statement] = field(default_factory=list)
    variant: str | None = None  # pacs.009: "COV" | "core"
    # pain.008 payment-information level
    payment_methods: list[Field] = field(default_factory=list)
    sequence_types: list[Field] = field(default_factory=list)
    collection_dates: list[Field] = field(default_factory=list)
    creditor_scheme_ids: list[Field] = field(default_factory=list)
    addresses: list[PostalAddress] = field(default_factory=list)


class _Locator:
    """Builds XPath-ish locations like /Document/.../CdtTrfTxInf[2]/Cdtr/Nm.

    Parent links and each element's path segment (local name, plus a
    1-based ``[n]`` index when same-named siblings exist) are computed
    in a single pass over the tree.  The previous implementation
    rescanned a parent's children for every field extracted, which made
    validation quadratic in the number of transactions sharing a parent
    (a 4,000-transaction pain.001 took ~45 s).  ``path()`` is now
    O(depth), so extraction is linear in document size.
    """

    def __init__(self, root: ET.Element) -> None:
        self._parent: dict[ET.Element, ET.Element] = {}
        self._segment: dict[ET.Element, str] = {root: self._local(root.tag)}
        for parent in root.iter():
            children = list(parent)
            if not children:
                continue
            counts: dict[str, int] = {}
            for child in children:
                name = self._local(child.tag)
                counts[name] = counts.get(name, 0) + 1
            seen: dict[str, int] = {}
            for child in children:
                name = self._local(child.tag)
                seen[name] = seen.get(name, 0) + 1
                self._parent[child] = parent
                self._segment[child] = (
                    f"{name}[{seen[name]}]" if counts[name] > 1 else name
                )

    @staticmethod
    def _local(tag: str) -> str:
        return tag.rpartition("}")[2]

    def path(self, element: ET.Element | None, fallback: str) -> str:
        if element is None:
            return fallback
        parts: list[str] = []
        node: ET.Element | None = element
        while node is not None:
            segment = self._segment.get(node)
            if segment is None:  # element outside the indexed tree
                segment = self._local(node.tag)
            parts.append(segment)
            node = self._parent.get(node)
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

    def account_id(
        self, parent: ET.Element, path: str, fallback: str
    ) -> tuple[str | None, Field]:
        """Identify an account element: IBAN, other ID, or nothing."""
        iban = self.field(parent, f"{path}/m:Id/m:IBAN", f"{fallback}/Id/IBAN")
        if iban.value is not None:
            return "IBAN", iban
        other = self.field(parent, f"{path}/m:Id/m:Othr/m:Id", f"{fallback}/Id/Othr/Id")
        if other.value is not None:
            return "Othr", other
        return None, Field(None, fallback)

    def addresses(self) -> list[PostalAddress]:
        """Every PstlAdr in the document (debtor/creditor/agent/...)."""
        structured_tags = {
            "StrtNm", "BldgNb", "BldgNm", "Flr", "PstBx", "Room",
            "PstCd", "TwnLctnNm", "DstrctNm", "CtrySubDvsn", "Dept",
            "SubDept",
        }
        found: list[PostalAddress] = []
        for element in self.root.iter():
            if _Locator._local(element.tag) != "PstlAdr":
                continue
            base = self.locator.path(element, "/Document//PstlAdr")
            found.append(PostalAddress(
                location=base,
                town=self.field(element, "m:TwnNm", f"{base}/TwnNm"),
                country=self.field(element, "m:Ctry", f"{base}/Ctry"),
                address_lines=self.fields(
                    element, "m:AdrLine", f"{base}/AdrLine"),
                has_structured_elements=any(
                    _Locator._local(child.tag) in structured_tags
                    for child in element
                ),
            ))
        return found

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
    service_levels: list[Field] = []
    local_instruments: list[Field] = []
    for pmt_inf in ex.findall(body, "m:PmtInf"):
        service_levels += ex.fields(
            pmt_inf, "m:PmtTpInf/m:SvcLvl/m:Cd", f"{base}/PmtInf/PmtTpInf/SvcLvl/Cd"
        )
        local_instruments += ex.fields(
            pmt_inf, "m:PmtTpInf/m:LclInstrm/m:Cd",
            f"{base}/PmtInf/PmtTpInf/LclInstrm/Cd",
        )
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
        debtor_acct = ex.account_id(pmt_inf, "m:DbtrAcct", f"{base}/PmtInf/DbtrAcct")
        debtor_agent_bic = ex.field(
            pmt_inf, "m:DbtrAgt/m:FinInstnId/m:BICFI", f"{base}/PmtInf/DbtrAgt"
        )
        for tx in ex.findall(pmt_inf, "m:CdtTrfTxInf"):
            service_levels += ex.fields(
                tx, "m:PmtTpInf/m:SvcLvl/m:Cd",
                f"{base}/PmtInf/CdtTrfTxInf/PmtTpInf/SvcLvl/Cd",
            )
            local_instruments += ex.fields(
                tx, "m:PmtTpInf/m:LclInstrm/m:Cd",
                f"{base}/PmtInf/CdtTrfTxInf/PmtTpInf/LclInstrm/Cd",
            )
            creditor_acct = ex.account_id(
                tx, "m:CdtrAcct", f"{base}/PmtInf/CdtTrfTxInf/CdtrAcct"
            )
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
                    account_ids=[
                        (debtor_acct[0] or "none", debtor_acct[1]),
                        (creditor_acct[0] or "none", creditor_acct[1]),
                    ],
                    debtor_agent_bic=debtor_agent_bic,
                    creditor_agent_bic=ex.field(
                        tx, "m:CdtrAgt/m:FinInstnId/m:BICFI",
                        f"{base}/PmtInf/CdtTrfTxInf/CdtrAgt",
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
        service_levels=service_levels,
        local_instruments=local_instruments,
    )


def _extract_pacs008(ex: _Extractor, body: ET.Element) -> Message:
    base = "/Document/FIToFICstmrCdtTrf"
    grp = ex.find(body, "m:GrpHdr")
    grp = grp if grp is not None else body
    transactions: list[Transaction] = []
    service_levels: list[Field] = []
    local_instruments: list[Field] = []
    for tx in ex.findall(body, "m:CdtTrfTxInf"):
        service_levels += ex.fields(
            tx, "m:PmtTpInf/m:SvcLvl/m:Cd", f"{base}/CdtTrfTxInf/PmtTpInf/SvcLvl/Cd"
        )
        local_instruments += ex.fields(
            tx, "m:PmtTpInf/m:LclInstrm/m:Cd",
            f"{base}/CdtTrfTxInf/PmtTpInf/LclInstrm/Cd",
        )
        debtor_acct = ex.account_id(tx, "m:DbtrAcct", f"{base}/CdtTrfTxInf/DbtrAcct")
        creditor_acct = ex.account_id(tx, "m:CdtrAcct", f"{base}/CdtTrfTxInf/CdtrAcct")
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
                account_ids=[
                    (debtor_acct[0] or "none", debtor_acct[1]),
                    (creditor_acct[0] or "none", creditor_acct[1]),
                ],
                debtor_agent_bic=ex.field(
                    tx, "m:DbtrAgt/m:FinInstnId/m:BICFI",
                    f"{base}/CdtTrfTxInf/DbtrAgt",
                ),
                creditor_agent_bic=ex.field(
                    tx, "m:CdtrAgt/m:FinInstnId/m:BICFI",
                    f"{base}/CdtTrfTxInf/CdtrAgt",
                ),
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
        service_levels=service_levels,
        local_instruments=local_instruments,
    )


def _header(ex: _Extractor, body: ET.Element, base: str) -> tuple[Field, Field]:
    grp = ex.find(body, "m:GrpHdr")
    grp = grp if grp is not None else body
    return (
        ex.field(grp, "m:MsgId", f"{base}/GrpHdr/MsgId"),
        ex.field(grp, "m:CreDtTm", f"{base}/GrpHdr/CreDtTm"),
    )


def _empty_field(location: str) -> Field:
    return Field(None, location)


def _status_entry(
    ex: _Extractor, parent: ET.Element, status_path: str, base: str,
    *, transaction: bool = False,
) -> StatusEntry:
    reason = ex.field(parent, "m:StsRsnInf/m:Rsn/m:Cd", f"{base}/StsRsnInf/Rsn/Cd")
    orgnl = (
        ex.field(parent, "m:OrgnlEndToEndId", f"{base}/OrgnlEndToEndId")
        if transaction else None
    )
    return StatusEntry(
        status=ex.field(parent, status_path, f"{base}/{status_path[2:]}"),
        reason_code=reason if reason.value is not None else None,
        orgnl_end_to_end_id=orgnl,
    )


def _extract_status_report(
    ex: _Extractor, body: ET.Element, message_type: str, family: str,
    body_name: str,
) -> Message:
    """pacs.002 / pain.002: who is reporting what about which original."""
    base = f"/Document/{body_name}"
    msg_id, creation = _header(ex, body, base)
    statuses: list[StatusEntry] = []
    original_refs: list[tuple[Field, Field]] = []
    for grp_sts in ex.findall(body, "m:OrgnlGrpInfAndSts"):
        original_refs.append((
            ex.field(grp_sts, "m:OrgnlMsgId", f"{base}/OrgnlGrpInfAndSts/OrgnlMsgId"),
            ex.field(
                grp_sts, "m:OrgnlMsgNmId", f"{base}/OrgnlGrpInfAndSts/OrgnlMsgNmId"
            ),
        ))
        if ex.find(grp_sts, "m:GrpSts") is not None:
            statuses.append(_status_entry(
                ex, grp_sts, "m:GrpSts", f"{base}/OrgnlGrpInfAndSts"))
        for tx in ex.findall(grp_sts, "m:TxInfAndSts"):
            statuses.append(_status_entry(
                ex, tx, "m:TxSts", f"{base}/OrgnlGrpInfAndSts/TxInfAndSts",
                transaction=True))
    # pain.002 nests transaction status under payment-information status.
    for pmt_sts in ex.findall(body, "m:OrgnlPmtInfAndSts"):
        if ex.find(pmt_sts, "m:PmtInfSts") is not None:
            statuses.append(_status_entry(
                ex, pmt_sts, "m:PmtInfSts", f"{base}/OrgnlPmtInfAndSts"))
        for tx in ex.findall(pmt_sts, "m:TxInfAndSts"):
            statuses.append(_status_entry(
                ex, tx, "m:TxSts", f"{base}/OrgnlPmtInfAndSts/TxInfAndSts",
                transaction=True))
    if not original_refs:
        original_refs.append((
            _empty_field(f"{base}/OrgnlGrpInfAndSts/OrgnlMsgId"),
            _empty_field(f"{base}/OrgnlGrpInfAndSts/OrgnlMsgNmId"),
        ))
    return Message(
        message_type=message_type, family=family, msg_id=msg_id,
        creation=creation, nb_of_txs=_empty_field(f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=None, transactions=[], statuses=statuses,
        original_refs=original_refs,
    )


def _extract_pacs009(ex: _Extractor, body: ET.Element) -> Message:
    base = "/Document/FIToFIFinInstnCdtTrf"
    grp = ex.find(body, "m:GrpHdr")
    grp = grp if grp is not None else body
    transactions: list[Transaction] = []
    is_cover = False
    for tx in ex.findall(body, "m:CdtTrfTxInf"):
        undrlyg = ex.find(tx, "m:UndrlygCstmrCdtTrf")
        if undrlyg is not None:
            is_cover = True
        uetr = ex.field(tx, "m:PmtId/m:UETR", f"{base}/CdtTrfTxInf/PmtId/UETR")
        instg = ex.field(
            tx, "m:InstgAgt/m:FinInstnId/m:BICFI", f"{base}/CdtTrfTxInf/InstgAgt")
        instd = ex.field(
            tx, "m:InstdAgt/m:FinInstnId/m:BICFI", f"{base}/CdtTrfTxInf/InstdAgt")
        undrlyg_base = f"{base}/CdtTrfTxInf/UndrlygCstmrCdtTrf"
        transactions.append(Transaction(
            end_to_end_id=ex.field(
                tx, "m:PmtId/m:EndToEndId", f"{base}/CdtTrfTxInf/PmtId/EndToEndId"),
            amount=ex.amount_field(
                tx, "m:IntrBkSttlmAmt", f"{base}/CdtTrfTxInf/IntrBkSttlmAmt"),
            debtor_name=_empty_field(f"{undrlyg_base}/Dbtr/Nm"),
            creditor_name=_empty_field(f"{undrlyg_base}/Cdtr/Nm"),
            ibans=(
                ex.fields(undrlyg, "m:DbtrAcct/m:Id/m:IBAN",
                          f"{undrlyg_base}/DbtrAcct/Id/IBAN")
                + ex.fields(undrlyg, "m:CdtrAcct/m:Id/m:IBAN",
                            f"{undrlyg_base}/CdtrAcct/Id/IBAN")
            ) if undrlyg is not None else [],
            bics=[f for f in (instg, instd) if f.value is not None],
            charge_bearers=ex.fields(tx, "m:ChrgBr", f"{base}/CdtTrfTxInf/ChrgBr"),
            uetr=uetr if uetr.value is not None else None,
            instg_agent_bic=instg,
            instd_agent_bic=instd,
            underlying_debtor_name=(
                ex.field(undrlyg, "m:Dbtr/m:Nm", f"{undrlyg_base}/Dbtr/Nm")
                if undrlyg is not None else None
            ),
            underlying_creditor_name=(
                ex.field(undrlyg, "m:Cdtr/m:Nm", f"{undrlyg_base}/Cdtr/Nm")
                if undrlyg is not None else None
            ),
        ))
    ctrl = ex.field(grp, "m:CtrlSum", f"{base}/GrpHdr/CtrlSum")
    msg_id, creation = _header(ex, body, base)
    return Message(
        message_type="pacs.009.001.08", family="pacs.009", msg_id=msg_id,
        creation=creation,
        nb_of_txs=ex.field(grp, "m:NbOfTxs", f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=ctrl if ctrl.value is not None else None,
        transactions=transactions,
        variant="COV" if is_cover else "core",
    )


def _extract_camt(
    ex: _Extractor, body: ET.Element, message_type: str, family: str,
    body_name: str, item_name: str,
) -> Message:
    """camt.053 statements / camt.054 notifications share one shape."""
    base = f"/Document/{body_name}"
    msg_id, creation = _header(ex, body, base)
    statements: list[Statement] = []
    extra_ibans: list[Field] = []
    extra_amounts: list[Field] = []
    for item in ex.findall(body, f"m:{item_name}"):
        item_base = f"{base}/{item_name}"
        kind, account = ex.account_id(item, "m:Acct", f"{item_base}/Acct")
        if kind == "IBAN":
            extra_ibans.append(account)
        balances: list[Balance] = []
        for bal in ex.findall(item, "m:Bal"):
            amount = ex.amount_field(bal, "m:Amt", f"{item_base}/Bal/Amt")
            extra_amounts.append(amount)
            balances.append(Balance(
                type_code=ex.field(
                    bal, "m:Tp/m:CdOrPrtry/m:Cd", f"{item_base}/Bal/Tp/CdOrPrtry/Cd"),
                amount=amount,
                credit_debit=ex.field(bal, "m:CdtDbtInd", f"{item_base}/Bal/CdtDbtInd"),
            ))
        entries: list[Entry] = []
        for ntry in ex.findall(item, "m:Ntry"):
            amount = ex.amount_field(ntry, "m:Amt", f"{item_base}/Ntry/Amt")
            extra_amounts.append(amount)
            booking = ex.field(ntry, "m:BookgDt/m:Dt", f"{item_base}/Ntry/BookgDt/Dt")
            if booking.value is None:
                booking = ex.field(
                    ntry, "m:BookgDt/m:DtTm", f"{item_base}/Ntry/BookgDt/Dt")
            entries.append(Entry(
                amount=amount,
                credit_debit=ex.field(
                    ntry, "m:CdtDbtInd", f"{item_base}/Ntry/CdtDbtInd"),
                booking_date=booking,
            ))
        declared = ex.field(
            item, "m:TxsSummry/m:TtlNtries/m:NbOfNtries",
            f"{item_base}/TxsSummry/TtlNtries/NbOfNtries")
        statements.append(Statement(
            stmt_id=ex.field(item, "m:Id", f"{item_base}/Id"),
            account_id=account, account_kind=kind,
            balances=balances, entries=entries,
            declared_entry_count=declared if declared.value is not None else None,
        ))
    return Message(
        message_type=message_type, family=family, msg_id=msg_id,
        creation=creation, nb_of_txs=_empty_field(f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=None, transactions=[], statements=statements,
        extra_ibans=extra_ibans, extra_amounts=extra_amounts,
    )



def _extract_pacs004(ex: _Extractor, body: ET.Element) -> Message:
    """pacs.004 payment return: undoing a settled payment, with reason."""
    base = "/Document/PmtRtr"
    grp = ex.find(body, "m:GrpHdr")
    grp = grp if grp is not None else body
    transactions: list[Transaction] = []
    extra_amounts: list[Field] = []
    service_levels: list[Field] = []
    for tx in ex.findall(body, "m:TxInf"):
        tx_base = f"{base}/TxInf"
        service_levels += ex.fields(
            tx, "m:OrgnlTxRef/m:PmtTpInf/m:SvcLvl/m:Cd",
            f"{tx_base}/OrgnlTxRef/PmtTpInf/SvcLvl/Cd")
        uetr = ex.field(tx, "m:OrgnlUETR", f"{tx_base}/OrgnlUETR")
        original_amount = ex.amount_field(
            tx, "m:OrgnlIntrBkSttlmAmt", f"{tx_base}/OrgnlIntrBkSttlmAmt")
        if original_amount.value is not None:
            extra_amounts.append(original_amount)
        debtor_acct = ex.account_id(
            tx, "m:OrgnlTxRef/m:DbtrAcct", f"{tx_base}/OrgnlTxRef/DbtrAcct")
        creditor_acct = ex.account_id(
            tx, "m:OrgnlTxRef/m:CdtrAcct", f"{tx_base}/OrgnlTxRef/CdtrAcct")
        transactions.append(Transaction(
            end_to_end_id=ex.field(
                tx, "m:RtrId", f"{tx_base}/RtrId"),
            amount=ex.amount_field(
                tx, "m:RtrdIntrBkSttlmAmt", f"{tx_base}/RtrdIntrBkSttlmAmt"),
            debtor_name=_empty_field(f"{tx_base}/OrgnlTxRef/Dbtr/Nm"),
            creditor_name=_empty_field(f"{tx_base}/OrgnlTxRef/Cdtr/Nm"),
            ibans=ex.fields(tx, "m:OrgnlTxRef/m:DbtrAcct/m:Id/m:IBAN",
                            f"{tx_base}/OrgnlTxRef/DbtrAcct/Id/IBAN")
            + ex.fields(tx, "m:OrgnlTxRef/m:CdtrAcct/m:Id/m:IBAN",
                        f"{tx_base}/OrgnlTxRef/CdtrAcct/Id/IBAN"),
            bics=ex.fields(tx, "m:InstgAgt/m:FinInstnId/m:BICFI",
                           f"{tx_base}/InstgAgt")
            + ex.fields(tx, "m:InstdAgt/m:FinInstnId/m:BICFI",
                        f"{tx_base}/InstdAgt"),
            charge_bearers=ex.fields(tx, "m:ChrgBr", f"{tx_base}/ChrgBr"),
            remittance=ex.fields(
                tx, "m:RtrRsnInf/m:AddtlInf", f"{tx_base}/RtrRsnInf/AddtlInf"),
            uetr=uetr if uetr.value is not None else None,
            account_ids=[
                (debtor_acct[0] or "none", debtor_acct[1]),
                (creditor_acct[0] or "none", creditor_acct[1]),
            ],
            original_msg_id=ex.field(
                tx, "m:OrgnlGrpInf/m:OrgnlMsgId",
                f"{tx_base}/OrgnlGrpInf/OrgnlMsgId"),
            original_msg_name=ex.field(
                tx, "m:OrgnlGrpInf/m:OrgnlMsgNmId",
                f"{tx_base}/OrgnlGrpInf/OrgnlMsgNmId"),
            original_end_to_end_id=ex.field(
                tx, "m:OrgnlEndToEndId", f"{tx_base}/OrgnlEndToEndId"),
            original_tx_id=ex.field(
                tx, "m:OrgnlTxId", f"{tx_base}/OrgnlTxId"),
            return_reason=ex.field(
                tx, "m:RtrRsnInf/m:Rsn/m:Cd", f"{tx_base}/RtrRsnInf/Rsn/Cd"),
            original_amount=original_amount,
        ))
    ctrl = ex.field(grp, "m:CtrlSum", f"{base}/GrpHdr/CtrlSum")
    msg_id, creation = _header(ex, body, base)
    return Message(
        message_type="pacs.004.001.10", family="pacs.004", msg_id=msg_id,
        creation=creation,
        nb_of_txs=ex.field(grp, "m:NbOfTxs", f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=ctrl if ctrl.value is not None else None,
        transactions=transactions, extra_amounts=extra_amounts,
        service_levels=service_levels,
    )


def _extract_pain008(ex: _Extractor, body: ET.Element) -> Message:
    """pain.008 direct debit initiation: creditor collects under mandate."""
    base = "/Document/CstmrDrctDbtInitn"
    grp = ex.find(body, "m:GrpHdr")
    grp = grp if grp is not None else body
    transactions: list[Transaction] = []
    payment_methods: list[Field] = []
    sequence_types: list[Field] = []
    collection_dates: list[Field] = []
    scheme_ids: list[Field] = []
    extra_chrg: list[Field] = []
    extra_bics: list[Field] = []
    service_levels: list[Field] = []
    local_instruments: list[Field] = []
    for pmt_inf in ex.findall(body, "m:PmtInf"):
        pi = f"{base}/PmtInf"
        payment_methods.append(ex.field(pmt_inf, "m:PmtMtd", f"{pi}/PmtMtd"))
        sequence_types.append(ex.field(
            pmt_inf, "m:PmtTpInf/m:SeqTp", f"{pi}/PmtTpInf/SeqTp"))
        service_levels += ex.fields(
            pmt_inf, "m:PmtTpInf/m:SvcLvl/m:Cd", f"{pi}/PmtTpInf/SvcLvl/Cd")
        local_instruments += ex.fields(
            pmt_inf, "m:PmtTpInf/m:LclInstrm/m:Cd",
            f"{pi}/PmtTpInf/LclInstrm/Cd")
        collection_dates.append(ex.field(
            pmt_inf, "m:ReqdColltnDt", f"{pi}/ReqdColltnDt"))
        extra_chrg += ex.fields(pmt_inf, "m:ChrgBr", f"{pi}/ChrgBr")
        extra_bics += ex.fields(
            pmt_inf, "m:CdtrAgt/m:FinInstnId/m:BICFI", f"{pi}/CdtrAgt")
        scheme_id = ex.field(
            pmt_inf, "m:CdtrSchmeId/m:Id/m:PrvtId/m:Othr/m:Id",
            f"{pi}/CdtrSchmeId/Id/PrvtId/Othr/Id")
        if scheme_id.value is None:
            scheme_id = ex.field(
                pmt_inf, "m:CdtrSchmeId/m:Id/m:OrgId/m:Othr/m:Id",
                f"{pi}/CdtrSchmeId/Id/PrvtId/Othr/Id")
        scheme_ids.append(scheme_id)
        creditor_name = ex.field(pmt_inf, "m:Cdtr/m:Nm", f"{pi}/Cdtr/Nm")
        creditor_iban = ex.fields(
            pmt_inf, "m:CdtrAcct/m:Id/m:IBAN", f"{pi}/CdtrAcct/Id/IBAN")
        creditor_acct = ex.account_id(pmt_inf, "m:CdtrAcct", f"{pi}/CdtrAcct")
        for tx in ex.findall(pmt_inf, "m:DrctDbtTxInf"):
            tx_base = f"{pi}/DrctDbtTxInf"
            debtor_acct = ex.account_id(tx, "m:DbtrAcct", f"{tx_base}/DbtrAcct")
            transactions.append(Transaction(
                end_to_end_id=ex.field(
                    tx, "m:PmtId/m:EndToEndId", f"{tx_base}/PmtId/EndToEndId"),
                amount=ex.amount_field(
                    tx, "m:InstdAmt", f"{tx_base}/InstdAmt"),
                debtor_name=ex.field(tx, "m:Dbtr/m:Nm", f"{tx_base}/Dbtr/Nm"),
                creditor_name=creditor_name,
                ibans=creditor_iban + ex.fields(
                    tx, "m:DbtrAcct/m:Id/m:IBAN", f"{tx_base}/DbtrAcct/Id/IBAN"),
                bics=ex.fields(tx, "m:DbtrAgt/m:FinInstnId/m:BICFI",
                               f"{tx_base}/DbtrAgt"),
                remittance=ex.fields(
                    tx, "m:RmtInf/m:Ustrd", f"{tx_base}/RmtInf/Ustrd"),
                account_ids=[
                    (debtor_acct[0] or "none", debtor_acct[1]),
                    (creditor_acct[0] or "none", creditor_acct[1]),
                ],
                mandate_id=ex.field(
                    tx, "m:DrctDbtTx/m:MndtRltdInf/m:MndtId",
                    f"{tx_base}/DrctDbtTx/MndtRltdInf/MndtId"),
                mandate_date=ex.field(
                    tx, "m:DrctDbtTx/m:MndtRltdInf/m:DtOfSgntr",
                    f"{tx_base}/DrctDbtTx/MndtRltdInf/DtOfSgntr"),
            ))
    ctrl = ex.field(grp, "m:CtrlSum", f"{base}/GrpHdr/CtrlSum")
    msg_id, creation = _header(ex, body, base)
    return Message(
        message_type="pain.008.001.08", family="pain.008", msg_id=msg_id,
        creation=creation,
        nb_of_txs=ex.field(grp, "m:NbOfTxs", f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=ctrl if ctrl.value is not None else None,
        transactions=transactions, extra_charge_bearers=extra_chrg,
        extra_bics=extra_bics, service_levels=service_levels,
        local_instruments=local_instruments,
        payment_methods=payment_methods, sequence_types=sequence_types,
        collection_dates=collection_dates, creditor_scheme_ids=scheme_ids,
    )


def _extract_pacs028(ex: _Extractor, body: ET.Element) -> Message:
    """pacs.028 status request: asking, not reporting (answer is pacs.002)."""
    base = "/Document/FIToFIPmtStsReq"
    transactions: list[Transaction] = []
    extra_amounts: list[Field] = []
    for tx in ex.findall(body, "m:TxInf"):
        tx_base = f"{base}/TxInf"
        uetr = ex.field(tx, "m:OrgnlUETR", f"{tx_base}/OrgnlUETR")
        original_amount = ex.amount_field(
            tx, "m:OrgnlIntrBkSttlmAmt", f"{tx_base}/OrgnlIntrBkSttlmAmt")
        if original_amount.value is not None:
            extra_amounts.append(original_amount)
        transactions.append(Transaction(
            end_to_end_id=_empty_field(f"{tx_base}/OrgnlEndToEndId"),
            amount=Field(None, f"{tx_base}/OrgnlIntrBkSttlmAmt"),
            debtor_name=_empty_field(f"{tx_base}/Dbtr/Nm"),
            creditor_name=_empty_field(f"{tx_base}/Cdtr/Nm"),
            uetr=uetr if uetr.value is not None else None,
            original_msg_id=ex.field(
                tx, "m:OrgnlGrpInf/m:OrgnlMsgId",
                f"{tx_base}/OrgnlGrpInf/OrgnlMsgId"),
            original_msg_name=ex.field(
                tx, "m:OrgnlGrpInf/m:OrgnlMsgNmId",
                f"{tx_base}/OrgnlGrpInf/OrgnlMsgNmId"),
            original_end_to_end_id=ex.field(
                tx, "m:OrgnlEndToEndId", f"{tx_base}/OrgnlEndToEndId"),
            original_tx_id=ex.field(
                tx, "m:OrgnlTxId", f"{tx_base}/OrgnlTxId"),
            original_amount=original_amount,
        ))
    msg_id, creation = _header(ex, body, base)
    return Message(
        message_type="pacs.028.001.03", family="pacs.028", msg_id=msg_id,
        creation=creation, nb_of_txs=_empty_field(f"{base}/GrpHdr/NbOfTxs"),
        ctrl_sum=None, transactions=transactions,
        extra_amounts=extra_amounts,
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
# Rule checks.  Each takes (message, now, profile) and yields findings.
# Profile-scoped rules (MXV039+) only run under their profile; the
# applicability filter in validate_bytes enforces that.
# --------------------------------------------------------------------------

Check = Callable[[Message, datetime, str], Iterable[Finding]]


def _check_msg_id(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    value = msg.msg_id.value
    if value is None:
        yield _finding("MXV004", msg.msg_id.location, "GrpHdr/MsgId is missing.")
    elif len(value) > 35:
        yield _finding(
            "MXV004", msg.msg_id.location,
            f"MsgId is {len(value)} characters; maximum is 35.",
        )


def _check_creation_parseable(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    if msg.creation.value is None:
        yield _finding("MXV005", msg.creation.location, "GrpHdr/CreDtTm is missing.")
    elif parse_datetime(msg.creation.value) is None:
        yield _finding(
            "MXV005", msg.creation.location,
            f"CreDtTm {msg.creation.value!r} is not a valid ISO 8601 date-time.",
        )


def _check_creation_not_future(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    if msg.creation.value is None:
        return
    parsed = parse_datetime(msg.creation.value)
    if parsed is not None and parsed > now + _FUTURE_TOLERANCE:
        yield _finding(
            "MXV006", msg.creation.location,
            f"CreDtTm {msg.creation.value} is in the future "
            f"(validator clock: {now.isoformat()}).",
        )


def _check_nb_of_txs(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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


def _check_ctrl_sum(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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


def _check_amount_positive(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    if msg.family == "pacs.028":
        return  # a status request carries no amount of its own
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


def _all_amounts(msg: Message) -> Iterator[Field]:
    if msg.family != "pacs.028":  # status request: no amount of its own
        for tx in msg.transactions:
            yield tx.amount
    yield from msg.extra_amounts


def _check_amount_decimals(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    for fld in _all_amounts(msg):
        amount = parse_amount(fld.value)
        currency = fld.currency
        if amount is None or currency not in CURRENCY_EXPONENTS:
            continue  # MXV009 / MXV011 / MXV012 cover those cases.
        exponent = CURRENCY_EXPONENTS[currency]
        places = max(0, -amount.as_tuple().exponent)
        if places > exponent:
            yield _finding(
                "MXV010", fld.location,
                f"Amount {amount} has {places} decimal places; "
                f"{currency} allows {exponent}.",
            )


def _check_currency_format(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    for fld in _all_amounts(msg):
        currency = fld.currency
        if currency is None:
            yield _finding(
                "MXV011", fld.location, "Amount has no Ccy attribute."
            )
        elif not _CURRENCY_RE.match(currency):
            yield _finding(
                "MXV011", fld.location,
                f"Currency {currency!r} is not a three-letter upper-case code.",
            )


def _check_currency_known(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    for fld in _all_amounts(msg):
        currency = fld.currency
        if (
            currency is not None
            and _CURRENCY_RE.match(currency)
            and currency not in CURRENCY_EXPONENTS
        ):
            yield _finding(
                "MXV012", fld.location,
                f"Currency {currency} is outside the documented known subset.",
            )


def _check_name(rule_id: str, label: str) -> Check:
    def check(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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
    for fld in msg.extra_ibans:
        if fld.location not in seen:
            seen.add(fld.location)
            yield fld
    for tx in msg.transactions:
        for fld in tx.ibans:
            if fld.location not in seen:
                seen.add(fld.location)
                yield fld


def _check_iban_format(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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


def _check_iban_checksum(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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


def _check_bic(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    for fld in _all_bics(msg):
        if fld.value is not None and not _BIC_RE.match(fld.value):
            yield _finding(
                "MXV017", fld.location,
                f"BIC {fld.value!r} does not match ISO 9362 format.",
            )


def _check_charge_bearer(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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
    msg: Message, now: datetime, profile: str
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
    msg: Message, now: datetime, profile: str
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


def _check_duplicate_end_to_end(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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


def _check_uetr(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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


def _check_remittance(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
    for tx in msg.transactions:
        for fld in tx.remittance:
            if fld.value is not None and len(fld.value) > 140:
                yield _finding(
                    "MXV023", fld.location,
                    f"Unstructured remittance information is "
                    f"{len(fld.value)} characters; maximum is 140.",
                )


def _check_end_to_end_present(msg: Message, now: datetime, profile: str) -> Iterator[Finding]:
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



# --- Status reports -------------------------------------------------------

def _check_status_code(msg, now, profile):
    for entry in msg.statuses:
        value = entry.status.value
        if value is None:
            yield _finding("MXV025", entry.status.location, "Status code is missing.")
        elif value not in STATUS_CODES:
            yield _finding(
                "MXV025", entry.status.location,
                f"Status code {value!r} is not in the documented subset "
                f"({', '.join(sorted(STATUS_CODES))}).",
            )


def _check_rejection_reason(msg, now, profile):
    for entry in msg.statuses:
        if entry.status.value == "RJCT" and (
            entry.reason_code is None or entry.reason_code.value is None
        ):
            yield _finding(
                "MXV026", entry.status.location,
                "Status is RJCT but no StsRsnInf/Rsn/Cd reason code is given.",
            )


def _check_original_reference(msg, now, profile):
    for msg_id, msg_name in msg.original_refs:
        if msg_id.value is None:
            yield _finding(
                "MXV027", msg_id.location,
                "OrgnlGrpInfAndSts/OrgnlMsgId is missing.",
            )
        if msg_name.value is None:
            yield _finding(
                "MXV027", msg_name.location,
                "OrgnlGrpInfAndSts/OrgnlMsgNmId is missing.",
            )


def _check_original_end_to_end(msg, now, profile):
    for entry in msg.statuses:
        if entry.orgnl_end_to_end_id is None:
            continue  # group / payment-information level
        if entry.orgnl_end_to_end_id.value is None:
            yield _finding(
                "MXV028", entry.orgnl_end_to_end_id.location,
                "TxInfAndSts/OrgnlEndToEndId is missing.",
            )


# --- pacs.009 -------------------------------------------------------------

def _check_fi_agent_bics(msg, now, profile):
    for tx in msg.transactions:
        for label, fld in (("InstgAgt", tx.instg_agent_bic),
                           ("InstdAgt", tx.instd_agent_bic)):
            if fld is None or fld.value is None:
                location = fld.location if fld else "/Document/FIToFIFinInstnCdtTrf"
                yield _finding(
                    "MXV029", location, f"{label} BICFI is missing."
                )


def _check_cover_underlying(msg, now, profile):
    for tx in msg.transactions:
        if tx.underlying_debtor_name is None:
            continue  # core FI transfer, not a cover payment
        for label, fld in (("debtor", tx.underlying_debtor_name),
                           ("creditor", tx.underlying_creditor_name)):
            if fld is None or fld.value is None:
                location = fld.location if fld else "/Document/FIToFIFinInstnCdtTrf"
                yield _finding(
                    "MXV030", location,
                    f"Cover payment is missing the underlying {label} name.",
                )
            elif len(fld.value) > 140:
                yield _finding(
                    "MXV030", fld.location,
                    f"Underlying {label} name is {len(fld.value)} characters; "
                    "maximum is 140.",
                )


# --- camt.053 / camt.054 --------------------------------------------------

def _check_account_identification(msg, now, profile):
    for stmt in msg.statements:
        if stmt.account_kind is None:
            yield _finding(
                "MXV031", stmt.account_id.location,
                "Account identification (Acct/Id) is missing.",
            )


def _check_statement_id(msg, now, profile):
    for stmt in msg.statements:
        if stmt.stmt_id.value is None:
            yield _finding(
                "MXV032", stmt.stmt_id.location,
                "Statement/notification Id is missing.",
            )


def _check_balance_type(msg, now, profile):
    for stmt in msg.statements:
        for bal in stmt.balances:
            value = bal.type_code.value
            if value is None:
                yield _finding(
                    "MXV033", bal.type_code.location,
                    "Balance type code is missing.",
                )
            elif value not in BALANCE_TYPES:
                yield _finding(
                    "MXV033", bal.type_code.location,
                    f"Balance type {value!r} is not in the documented subset "
                    f"({', '.join(sorted(BALANCE_TYPES))}).",
                )


def _check_credit_debit(msg, now, profile):
    for stmt in msg.statements:
        fields = [bal.credit_debit for bal in stmt.balances]
        fields += [entry.credit_debit for entry in stmt.entries]
        for fld in fields:
            if fld.value is None:
                yield _finding(
                    "MXV034", fld.location, "CdtDbtInd is missing."
                )
            elif fld.value not in CREDIT_DEBIT_INDICATORS:
                yield _finding(
                    "MXV034", fld.location,
                    f"CdtDbtInd {fld.value!r} is not CRDT or DBIT.",
                )


def _check_entry_amount(msg, now, profile):
    for stmt in msg.statements:
        for entry in stmt.entries:
            amount = parse_amount(entry.amount.value)
            if entry.amount.value is None:
                yield _finding(
                    "MXV035", entry.amount.location, "Entry amount is missing."
                )
            elif amount is None:
                yield _finding(
                    "MXV035", entry.amount.location,
                    f"Entry amount {entry.amount.value!r} is not numeric.",
                )
            elif amount <= 0:
                yield _finding(
                    "MXV035", entry.amount.location,
                    f"Entry amount {amount} must be greater than zero; "
                    "direction comes from CdtDbtInd.",
                )


def _check_booking_date(msg, now, profile):
    for stmt in msg.statements:
        for entry in stmt.entries:
            value = entry.booking_date.value
            if value is not None and parse_date(value) is None:
                yield _finding(
                    "MXV036", entry.booking_date.location,
                    f"BookgDt {value!r} is not a valid date.",
                )


def _signed(amount: Decimal, indicator: str | None) -> Decimal | None:
    if indicator == "CRDT":
        return amount
    if indicator == "DBIT":
        return -amount
    return None


def _check_balance_equation(msg, now, profile):
    for stmt in msg.statements:
        opening = next(
            (b for b in stmt.balances if b.type_code.value == "OPBD"), None)
        closing = next(
            (b for b in stmt.balances if b.type_code.value == "CLBD"), None)
        if opening is None or closing is None:
            continue
        currencies = {opening.amount.currency, closing.amount.currency}
        currencies |= {e.amount.currency for e in stmt.entries}
        if len(currencies) != 1:
            continue  # multi-currency statement: equation is per currency
        op_amt = parse_amount(opening.amount.value)
        cl_amt = parse_amount(closing.amount.value)
        if op_amt is None or cl_amt is None:
            continue
        op_signed = _signed(op_amt, opening.credit_debit.value)
        cl_signed = _signed(cl_amt, closing.credit_debit.value)
        if op_signed is None or cl_signed is None:
            continue  # MXV034 reports the broken indicator
        movement = Decimal("0")
        for entry in stmt.entries:
            amount = parse_amount(entry.amount.value)
            signed = (
                _signed(amount, entry.credit_debit.value)
                if amount is not None else None
            )
            if signed is None:
                movement = None
                break
            movement += signed
        if movement is None:
            continue
        expected = op_signed + movement
        if cl_signed != expected:
            yield _finding(
                "MXV037", closing.amount.location,
                f"Closing balance does not reconcile: OPBD {op_signed} "
                f"+ entries {movement} = {expected}, but CLBD is "
                f"{cl_signed} (signed, {next(iter(currencies))}).",
            )


def _check_entry_count(msg, now, profile):
    for stmt in msg.statements:
        declared_field = stmt.declared_entry_count
        if declared_field is None or declared_field.value is None:
            continue
        try:
            declared = int(declared_field.value)
        except ValueError:
            yield _finding(
                "MXV038", declared_field.location,
                f"NbOfNtries {declared_field.value!r} is not an integer.",
            )
            continue
        if declared != len(stmt.entries):
            yield _finding(
                "MXV038", declared_field.location,
                f"NbOfNtries declares {declared} but the statement "
                f"contains {len(stmt.entries)} entr"
                f"{'y' if len(stmt.entries) == 1 else 'ies'}.",
            )


# --- Scheme profile overlays ----------------------------------------------

def _check_sepa_currency(msg, now, profile):
    for tx in msg.transactions:
        currency = tx.amount.currency
        if currency is not None and currency != "EUR":
            yield _finding(
                "MXV039", tx.amount.location,
                f"Currency {currency} under the {profile} profile; "
                "SEPA settles in EUR only.",
            )


def _all_charge_bearers(msg):
    yield from msg.extra_charge_bearers
    for tx in msg.transactions:
        yield from tx.charge_bearers


def _check_sepa_charges(msg, now, profile):
    for fld in _all_charge_bearers(msg):
        if fld.value is not None and fld.value != "SLEV":
            yield _finding(
                "MXV040", fld.location,
                f"ChrgBr {fld.value} under the {profile} profile; "
                "SEPA charges must be SLEV.",
            )


def _check_sepa_accounts(msg, now, profile):
    for tx in msg.transactions:
        for kind, fld in tx.account_ids:
            if kind != "IBAN":
                yield _finding(
                    "MXV041", fld.location,
                    f"Account identified by {kind} under the {profile} "
                    "profile; SEPA requires IBAN identification.",
                )


def _check_sepa_service_level(msg, now, profile):
    if not any(f.value == "SEPA" for f in msg.service_levels):
        location = (
            msg.service_levels[0].location if msg.service_levels
            else "/Document"
        )
        yield _finding(
            "MXV042", location,
            "No SvcLvl/Cd = SEPA declared under the sepa profile.",
        )


def _check_instant_instrument(msg, now, profile):
    declared = [f.value for f in msg.local_instruments + msg.service_levels]
    if "INST" not in declared:
        yield _finding(
            "MXV043", "/Document",
            "No LclInstrm/Cd = INST or SvcLvl/Cd = INST declared under "
            "the sepa-instant profile.",
        )


def _check_cross_border_uetr(msg, now, profile):
    for tx in msg.transactions:
        if tx.uetr is None or tx.uetr.value is None:
            yield _finding(
                "MXV044", tx.end_to_end_id.location,
                "UETR is missing under the cross-border profile "
                "(SWIFT gpi tracking).",
            )


def _check_cross_border_agents(msg, now, profile):
    for tx in msg.transactions:
        for label, fld in (("DbtrAgt", tx.debtor_agent_bic),
                           ("CdtrAgt", tx.creditor_agent_bic)):
            if fld is None or fld.value is None:
                location = fld.location if fld else "/Document/FIToFICstmrCdtTrf"
                yield _finding(
                    "MXV045", location,
                    f"{label} BICFI is missing under the cross-border profile.",
                )


def _check_cross_border_charges(msg, now, profile):
    for fld in _all_charge_bearers(msg):
        if fld.value == "SLEV":
            yield _finding(
                "MXV046", fld.location,
                "ChrgBr SLEV under the cross-border profile; SLEV is a "
                "SEPA convention — use DEBT, CRED or SHAR.",
            )



# --- Postal addresses -----------------------------------------------------

_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")


def _check_address_town_country(msg, now, profile):
    for address in msg.addresses:
        if address.form == "unstructured":
            continue  # MXV050 judges that form, per profile
        missing = []
        if address.town.value is None:
            missing.append("TwnNm")
        if address.country.value is None:
            missing.append("Ctry")
        if missing:
            yield _finding(
                "MXV047", address.location,
                f"{address.form} postal address is missing "
                f"{' and '.join(missing)}; structured/hybrid addresses "
                "require both TwnNm and Ctry.",
            )


def _check_address_country(msg, now, profile):
    for address in msg.addresses:
        value = address.country.value
        if value is not None and not _COUNTRY_RE.match(value):
            yield _finding(
                "MXV048", address.country.location,
                f"Ctry {value!r} is not an ISO 3166-1 alpha-2 code.",
            )


def _check_hybrid_limits(msg, now, profile):
    for address in msg.addresses:
        if address.form != "hybrid":
            continue
        if len(address.address_lines) > 2:
            yield _finding(
                "MXV049", address.location,
                f"Hybrid address carries {len(address.address_lines)} "
                "AdrLine elements; maximum is 2.",
            )
        for line in address.address_lines:
            if line.value is not None and len(line.value) > 70:
                yield _finding(
                    "MXV049", line.location,
                    f"Hybrid AdrLine is {len(line.value)} characters; "
                    "maximum is 70.",
                )


def _check_unstructured_address(msg, now, profile):
    for address in msg.addresses:
        if address.form == "unstructured":
            yield _finding(
                "MXV050", address.location,
                f"Fully unstructured postal address under the {profile} "
                "profile. Still accepted — the Nov 2026 removal was "
                "deferred with no new date — but migrate to hybrid or "
                "structured.",
            )


def _check_town_duplication(msg, now, profile):
    for address in msg.addresses:
        town = address.town.value
        if not town:
            continue
        pattern = re.compile(
            r"(?<![A-Za-z])" + re.escape(town) + r"(?![A-Za-z])",
            re.IGNORECASE,
        )
        for line in address.address_lines:
            if line.value and pattern.search(line.value):
                yield _finding(
                    "MXV051", line.location,
                    f"Town name {town!r} appears in both TwnNm and "
                    "AdrLine; remove it from the address line.",
                )


# --- CBPR+ tightening -------------------------------------------------------

def _check_cbpr_one_transaction(msg, now, profile):
    if msg.family == "pacs.002":
        count = sum(
            1 for entry in msg.statuses
            if entry.orgnl_end_to_end_id is not None
        )
    else:
        count = len(msg.transactions)
    if count > 1:
        yield _finding(
            "MXV052", "/Document",
            f"Message carries {count} transactions under the "
            "cross-border (CBPR+) profile; CBPR+ is one transaction "
            "per message.",
        )


_UETR_V4_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)


def _check_cbpr_uetr_format(msg, now, profile):
    for tx in msg.transactions:
        if tx.uetr is None or tx.uetr.value is None:
            continue
        try:
            uuid.UUID(tx.uetr.value)
        except (ValueError, AttributeError):
            continue  # MXV022 already reports a non-UUID UETR
        if not _UETR_V4_RE.match(tx.uetr.value):
            yield _finding(
                "MXV053", tx.uetr.location,
                f"UETR {tx.uetr.value!r} is not a lower-case UUIDv4 "
                "(CBPR+ requires lower-case UUIDv4, unchanged across "
                "hops).",
            )




# --- pacs.004 / pain.008 / pacs.028 / camt.052 ---------------------------

def _check_original_group(rule_id):
    def check(msg, now, profile):
        for tx in msg.transactions:
            for label, fld in (("OrgnlMsgId", tx.original_msg_id),
                               ("OrgnlMsgNmId", tx.original_msg_name)):
                if fld is None or fld.value is None:
                    location = fld.location if fld else "/Document"
                    yield _finding(
                        rule_id, location,
                        f"OrgnlGrpInf/{label} is missing.")
    return check


def _check_return_reason(msg, now, profile):
    for tx in msg.transactions:
        if tx.return_reason is None or tx.return_reason.value is None:
            location = (tx.return_reason.location if tx.return_reason
                        else "/Document/PmtRtr/TxInf/RtrRsnInf/Rsn/Cd")
            yield _finding(
                "MXV055", location,
                "Return reason code RtrRsnInf/Rsn/Cd is missing.")


def _check_return_amount(msg, now, profile):
    for tx in msg.transactions:
        original = tx.original_amount
        if original is None or original.value is None:
            continue
        returned = parse_amount(tx.amount.value)
        original_amt = parse_amount(original.value)
        if returned is None or original_amt is None:
            continue  # MXV009 covers a broken returned amount
        if tx.amount.currency != original.currency:
            continue  # FX return: not comparable without a rate
        if returned > original_amt:
            yield _finding(
                "MXV056", tx.amount.location,
                f"Returned amount {returned} {tx.amount.currency} exceeds "
                f"the original {original_amt} {original.currency}.")


def _check_return_original_tx(msg, now, profile):
    for tx in msg.transactions:
        refs = (tx.original_end_to_end_id, tx.original_tx_id)
        if all(f is None or f.value is None for f in refs):
            location = (tx.original_end_to_end_id.location
                        if tx.original_end_to_end_id else "/Document/PmtRtr")
            yield _finding(
                "MXV057", location,
                "Neither OrgnlEndToEndId nor OrgnlTxId identifies the "
                "original transaction.")


def _check_dd_method_sequence(msg, now, profile):
    for fld in msg.payment_methods:
        if fld.value != "DD":
            yield _finding(
                "MXV058", fld.location,
                f"PmtMtd {fld.value!r} in a pain.008; direct debit "
                "initiation requires DD.")
    for fld in msg.sequence_types:
        if fld.value is None:
            yield _finding("MXV058", fld.location, "SeqTp is missing.")
        elif fld.value not in SEQUENCE_TYPES:
            yield _finding(
                "MXV058", fld.location,
                f"SeqTp {fld.value!r} is not one of "
                "FRST, RCUR, FNAL, OOFF.")


def _check_mandate(msg, now, profile):
    for tx in msg.transactions:
        if tx.mandate_id is None or tx.mandate_id.value is None:
            location = (tx.mandate_id.location if tx.mandate_id
                        else "/Document/CstmrDrctDbtInitn")
            yield _finding("MXV059", location, "Mandate reference MndtId is missing.")
        fld = tx.mandate_date
        if fld is None or fld.value is None:
            location = fld.location if fld else "/Document/CstmrDrctDbtInitn"
            yield _finding(
                "MXV059", location, "Mandate signature date DtOfSgntr is missing.")
        else:
            parsed = parse_date(fld.value)
            if parsed is None:
                yield _finding(
                    "MXV059", fld.location,
                    f"DtOfSgntr {fld.value!r} is not a valid date.")
            elif parsed > now.date():
                yield _finding(
                    "MXV059", fld.location,
                    f"DtOfSgntr {parsed.isoformat()} is in the future; a "
                    "mandate cannot be signed tomorrow.")


def _check_creditor_scheme_id(msg, now, profile):
    for fld in msg.creditor_scheme_ids:
        if fld.value is None:
            yield _finding(
                "MXV060", fld.location,
                "Creditor scheme identification CdtrSchmeId is missing.")


def _check_collection_date_present(msg, now, profile):
    for fld in msg.collection_dates:
        if fld.value is None:
            yield _finding("MXV061", fld.location, "ReqdColltnDt is missing.")
        elif parse_date(fld.value) is None:
            yield _finding(
                "MXV061", fld.location,
                f"ReqdColltnDt {fld.value!r} is not a valid date.")


def _check_collection_date_not_past(msg, now, profile):
    for fld in msg.collection_dates:
        if fld.value is None:
            continue
        parsed = parse_date(fld.value)
        if parsed is not None and parsed < now.date():
            yield _finding(
                "MXV062", fld.location,
                f"Requested collection date {parsed.isoformat()} is in "
                f"the past (today: {now.date().isoformat()}).")


def _check_status_request_tx_ref(msg, now, profile):
    for tx in msg.transactions:
        refs = (tx.original_end_to_end_id, tx.original_tx_id, tx.uetr)
        if all(f is None or f.value is None for f in refs):
            location = (tx.original_end_to_end_id.location
                        if tx.original_end_to_end_id
                        else "/Document/FIToFIPmtStsReq")
            yield _finding(
                "MXV064", location,
                "No OrgnlEndToEndId, OrgnlTxId or OrgnlUETR identifies "
                "the transaction whose status is requested.")


def _check_interim_balances(msg, now, profile):
    for stmt in msg.statements:
        for bal in stmt.balances:
            if bal.type_code.value in ("OPBD", "CLBD"):
                yield _finding(
                    "MXV065", bal.type_code.location,
                    f"Balance type {bal.type_code.value} in a camt.052 "
                    "interim report; interim balances are ITBD/ITAV "
                    "(OPBD/CLBD belong to the camt.053 statement).")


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
    "MXV025": _check_status_code,
    "MXV026": _check_rejection_reason,
    "MXV027": _check_original_reference,
    "MXV028": _check_original_end_to_end,
    "MXV029": _check_fi_agent_bics,
    "MXV030": _check_cover_underlying,
    "MXV031": _check_account_identification,
    "MXV032": _check_statement_id,
    "MXV033": _check_balance_type,
    "MXV034": _check_credit_debit,
    "MXV035": _check_entry_amount,
    "MXV036": _check_booking_date,
    "MXV037": _check_balance_equation,
    "MXV038": _check_entry_count,
    "MXV039": _check_sepa_currency,
    "MXV040": _check_sepa_charges,
    "MXV041": _check_sepa_accounts,
    "MXV042": _check_sepa_service_level,
    "MXV043": _check_instant_instrument,
    "MXV044": _check_cross_border_uetr,
    "MXV045": _check_cross_border_agents,
    "MXV046": _check_cross_border_charges,
    "MXV047": _check_address_town_country,
    "MXV048": _check_address_country,
    "MXV049": _check_hybrid_limits,
    "MXV050": _check_unstructured_address,
    "MXV051": _check_town_duplication,
    "MXV052": _check_cbpr_one_transaction,
    "MXV053": _check_cbpr_uetr_format,
    "MXV054": _check_original_group("MXV054"),
    "MXV055": _check_return_reason,
    "MXV056": _check_return_amount,
    "MXV057": _check_return_original_tx,
    "MXV058": _check_dd_method_sequence,
    "MXV059": _check_mandate,
    "MXV060": _check_creditor_scheme_id,
    "MXV061": _check_collection_date_present,
    "MXV062": _check_collection_date_not_past,
    "MXV063": _check_original_group("MXV063"),
    "MXV064": _check_status_request_tx_ref,
    "MXV065": _check_interim_balances,
}


# --------------------------------------------------------------------------
# Scheme profiles
# --------------------------------------------------------------------------

def detect_profile(msg: Message) -> str:
    """Auto-detect the scheme profile from message signals.

    Heuristics (documented in docs/message-map.md; an explicit
    --profile always overrides):

    1. LclInstrm/Cd or SvcLvl/Cd = INST  -> sepa-instant
       (checked first: SCT Inst messages often also carry SvcLvl SEPA)
    2. SvcLvl/Cd = SEPA                  -> sepa
    3. pacs.008 with a UETR and (a non-EUR amount or DEBT/SHAR/CRED
       charges)                          -> cross-border
    4. otherwise                         -> generic
    """
    declared = [f.value for f in msg.local_instruments + msg.service_levels]
    if "INST" in declared:
        return "sepa-instant"
    if "SEPA" in [f.value for f in msg.service_levels]:
        return "sepa"
    if msg.family in ("pacs.008", "pacs.004") and any(
        tx.uetr is not None and tx.uetr.value for tx in msg.transactions
    ):
        non_eur = any(
            tx.amount.currency not in (None, "EUR") for tx in msg.transactions
        )
        xb_charges = any(
            f.value in ("DEBT", "SHAR", "CRED") for f in _all_charge_bearers(msg)
        )
        if non_eur or xb_charges:
            return "cross-border"
    return "generic"


def _rule_applies(applies_to: str, family: str, profile: str) -> bool:
    """Applicability: "all", family comma-list, or profile overlay.

    Profile overlays look like "profile:sepa,sepa-instant
    (pain.001,pacs.008)": the rule runs only under those profiles and
    only for those families.
    """
    if applies_to == "all":
        return True
    if applies_to.startswith("profile:"):
        profiles_part, _, families_part = applies_to[len("profile:"):].partition(" ")
        profiles = [p.strip() for p in profiles_part.split(",")]
        families = [
            f.strip() for f in families_part.strip("()").split(",") if f.strip()
        ]
        return profile in profiles and (not families or family in families)
    return family in [f.strip() for f in applies_to.split(",")]


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

_EXTRACTORS = {
    "pain.001.001.09": lambda ex, body: _extract_pain001(ex, body),
    "pacs.008.001.08": lambda ex, body: _extract_pacs008(ex, body),
    "pacs.002.001.10": lambda ex, body: _extract_status_report(
        ex, body, "pacs.002.001.10", "pacs.002", "FIToFIPmtStsRpt"),
    "pain.002.001.10": lambda ex, body: _extract_status_report(
        ex, body, "pain.002.001.10", "pain.002", "CstmrPmtStsRpt"),
    "pacs.009.001.08": lambda ex, body: _extract_pacs009(ex, body),
    "camt.053.001.08": lambda ex, body: _extract_camt(
        ex, body, "camt.053.001.08", "camt.053", "BkToCstmrStmt", "Stmt"),
    "camt.054.001.08": lambda ex, body: _extract_camt(
        ex, body, "camt.054.001.08", "camt.054", "BkToCstmrDbtCdtNtfctn",
        "Ntfctn"),
    "pacs.004.001.10": lambda ex, body: _extract_pacs004(ex, body),
    "pain.008.001.08": lambda ex, body: _extract_pain008(ex, body),
    "pacs.028.001.03": lambda ex, body: _extract_pacs028(ex, body),
    "camt.052.001.08": lambda ex, body: _extract_camt(
        ex, body, "camt.052.001.08", "camt.052", "BkToCstmrAcctRpt",
        "Rpt"),
}


def validate_bytes(
    data: bytes,
    source: str = "<input>",
    *,
    now: datetime | None = None,
    max_bytes: int = MAX_MESSAGE_BYTES,
    profile: str = "auto",
) -> ValidationResult:
    """Validate one message.  Never raises for bad *input*.

    ``profile`` is "auto" (detect from message signals) or one of
    PROFILES to force a scheme rulebook.  Raises ValueError only for
    the size limit or an unknown profile — operational/programmer
    errors the CLI reports as usage errors, not message findings.
    """
    if len(data) > max_bytes:
        raise ValueError(
            f"input is {len(data)} bytes; limit is {max_bytes} bytes"
        )
    if profile != "auto" and profile not in PROFILES:
        raise ValueError(
            f"unknown profile {profile!r}; choose auto or one of {PROFILES}"
        )
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    profile_source = "auto" if profile == "auto" else "explicit"

    def _result(source_, message_type_, findings_, applied, variant=None):
        labels, entries = validated_against(applied, message_type_)
        return ValidationResult(
            source_, message_type_, findings_,
            profile=applied, profile_source=profile_source,
            variant=variant, validated_against=labels, rulebooks=entries,
            mxscope_version=MXSCOPE_VERSION,
        )

    fallback_profile = "generic" if profile == "auto" else profile

    # Security guard before any XML parsing (MXV002).
    if _DOCTYPE_RE.search(data):
        return _result(
            source, None,
            [_finding("MXV002", "/", "DOCTYPE/ENTITY declarations are not allowed.")],
            fallback_profile,
        )

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        return _result(
            source, None,
            [_finding("MXV001", "/", f"XML is not well-formed: {exc}")],
            fallback_profile,
        )

    namespace = root.tag[1:].partition("}")[0] if root.tag.startswith("{") else ""
    supported = SUPPORTED_MESSAGES.get(namespace)
    if supported is None or _Locator._local(root.tag) != "Document":
        found = namespace or "(no namespace)"
        return _result(
            source, None,
            [_finding(
                "MXV003", "/Document",
                f"Unsupported message namespace {found!r}. Supported: "
                + ", ".join(sorted(SUPPORTED_MESSAGES)),
            )],
            fallback_profile,
        )

    message_type, body_name = supported
    extractor = _Extractor(root, namespace)
    body = extractor.find(root, f"m:{body_name}")
    if body is None:
        return _result(
            source, message_type,
            [_finding(
                "MXV003", "/Document",
                f"Expected /Document/{body_name} for {message_type}.",
            )],
            fallback_profile,
        )

    message = _EXTRACTORS[message_type](extractor, body)
    message.addresses = extractor.addresses()
    applied_profile = detect_profile(message) if profile == "auto" else profile

    findings: list[Finding] = []
    for rule_id in sorted(RULE_CHECKS):
        rule = RULES_BY_ID[rule_id]
        if not _rule_applies(rule.applies_to, message.family, applied_profile):
            continue
        findings.extend(RULE_CHECKS[rule_id](message, now, applied_profile))
    # Stable, readable order: errors first, then warnings, each by rule ID.
    findings.sort(key=lambda f: (f.severity.value != "error", f.rule_id, f.location))
    return _result(
        source, message_type, findings, applied_profile,
        variant=message.variant,
    )


def validate_text(
    text: str, source: str = "<input>", **kwargs
) -> ValidationResult:
    return validate_bytes(text.encode("utf-8"), source, **kwargs)
