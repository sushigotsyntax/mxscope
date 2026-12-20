# Rule catalogue

Every finding this tool can report, with its stable ID and the
**rulebook it comes from** (`Source` column; registry and versions in
[rulebooks.md](rulebooks.md)). IDs never change meaning; new rules get
new IDs (see [ADR 0002](adr/0002-rule-catalogue-as-data.md)). A test
(`tests/test_catalogue.py`) asserts this table, the catalogue in
`src/mx_message_validator/rules.py`, and the check functions stay in sync.

**Severity policy:** *error* = the message would be rejected or misrouted,
or breaks a stated business rule; only errors make a message invalid and
drive CLI exit code 1. *warning* = suspicious but possibly legitimate
(clock skew, a date already past, a currency outside the documented subset,
a fully unstructured address while its removal is deferred).

Rules `MXV039`–`MXV046` and `MXV050`, `MXV052`–`MXV053` are
**scheme-profile overlays**: they only run under the named profile (see
[message-map.md](message-map.md) and
[ADR 0004](adr/0004-scheme-profiles-as-rulebook-overlays.md)). The same
message can be valid under one profile and invalid under another — that
is the point: scheme rulebooks differ even when the message definition
does not. Postal-address rules `MXV047`–`MXV051` follow the EPC/SWIFT
address guidance timeline in [rulebooks.md](rulebooks.md).

| ID | Severity | Source | Applies to | Rule | What is checked | Remediation |
|---|---|---|---|---|---|---|
| MXV001 | error | mxscope-business-rules | all | XML is well-formed | The input parses as a single XML document. | Fix the XML syntax error at the reported line/column and resend. |
| MXV002 | error | mxscope-business-rules | all | No DOCTYPE or ENTITY declarations | DOCTYPE/ENTITY declarations are rejected before parsing to prevent XXE and entity-expansion (billion-laughs) attacks. ISO 20022 messages never need a DTD. | Remove the DOCTYPE declaration; send plain XML without entities. |
| MXV003 | error | iso20022-base | all | Supported message type and version | The root namespace identifies a supported message definition (pain.001.001.09, pain.002.001.10, pacs.002.001.10, pacs.008.001.08, pacs.009.001.08, camt.053.001.08 or camt.054.001.08). | Send a supported message version, or extend SUPPORTED_MESSAGES with tests before accepting a new one. |
| MXV004 | error | iso20022-base | all | Group header MsgId present, max 35 characters | GrpHdr/MsgId is present, non-empty and at most 35 characters (Max35Text). It is the sender's unique message reference. | Set GrpHdr/MsgId to a unique reference of 1–35 characters. |
| MXV005 | error | iso20022-base | all | CreDtTm present and parseable | GrpHdr/CreDtTm is present and a valid ISO 8601 date-time. | Set GrpHdr/CreDtTm to e.g. 2026-12-21T09:30:00+01:00. |
| MXV006 | warning | mxscope-business-rules | all | CreDtTm is not in the future | GrpHdr/CreDtTm is not more than 5 minutes ahead of the validator's clock (tolerance for sender clock skew). Warning, not error, because the sender's clock may legitimately differ. | Check the sending system's clock and timezone offset. |
| MXV007 | error | mxscope-business-rules | pain.001,pacs.008,pacs.009 | NbOfTxs matches the transaction count | GrpHdr/NbOfTxs is a positive integer equal to the number of CdtTrfTxInf elements in the message. | Set NbOfTxs to the actual number of transactions. |
| MXV008 | error | mxscope-business-rules | all | CtrlSum equals the sum of amounts | When GrpHdr/CtrlSum is present it equals the sum of instructed (pain.001) / interbank settlement (pacs.008) amounts, compared exactly with Decimal arithmetic. | Recompute CtrlSum from the transaction amounts, or omit it. |
| MXV009 | error | iso20022-base | all | Amount present and greater than zero | Each transaction amount (InstdAmt / IntrBkSttlmAmt) is present, numeric and > 0. | Set a positive amount for every transaction. |
| MXV010 | error | iso20022-base | all | Amount decimal places fit the currency | The amount has no more decimal places than the currency's minor-unit exponent (EUR/USD 2, JPY/KRW 0, KWD/BHD/OMR 3). | Round the amount to the currency's decimal places. |
| MXV011 | error | iso20022-base | all | Currency code format | The Ccy attribute is a three-letter upper-case code. | Use an ISO 4217 alphabetic code, e.g. EUR. |
| MXV012 | warning | mxscope-business-rules | all | Currency is in the known subset | The currency is in this tool's documented ISO 4217 subset. Warning only: a real currency outside the subset is not an error. | Verify the code; if it is a genuine ISO 4217 currency, extend the subset in reference.py. |
| MXV013 | error | iso20022-base | pain.001,pacs.008 | Debtor name present, max 140 characters | Dbtr/Nm is present, non-empty and at most 140 characters. | Provide the debtor's name (max 140 characters). |
| MXV014 | error | iso20022-base | pain.001,pacs.008 | Creditor name present, max 140 characters | Cdtr/Nm is present, non-empty and at most 140 characters. | Provide the creditor's name (max 140 characters). |
| MXV015 | error | iso20022-base | all | IBAN format and country length | Each IBAN matches the ISO 13616 format and, for countries in the documented subset, the registry length for that country. | Correct the IBAN; check country code and total length. |
| MXV016 | error | iso20022-base | all | IBAN mod-97 checksum | Each IBAN passes the ISO 13616 mod-97 check (remainder 1). | Re-check the IBAN digits; the check digits do not match. |
| MXV017 | error | iso20022-base | all | BIC format | Each BICFI present matches ISO 9362 format: 4-letter institution, 2-letter country, 2-character location, optional 3-char branch. | Correct the BIC, e.g. DEUTDEFF or DEUTDEFF500. |
| MXV018 | error | iso20022-base | all | Charge bearer is a valid code | ChrgBr, when present, is one of DEBT, CRED, SHAR, SLEV. | Use DEBT, CRED, SHAR or SLEV. |
| MXV019 | error | iso20022-base | pain.001 | Requested execution date present and parseable | Each PmtInf has ReqdExctnDt (Dt or DtTm) with a valid date. | Set ReqdExctnDt/Dt to e.g. 2027-01-15. |
| MXV020 | warning | mxscope-business-rules | pain.001 | Requested execution date is not in the past | ReqdExctnDt is today or later. Warning, not error: a past date is typically executed immediately rather than rejected, but it usually signals a stale instruction. | Confirm the execution date, or move it to a future business day. |
| MXV021 | error | mxscope-business-rules | all | EndToEndId unique within the message | No EndToEndId value repeats within one message (the literal NOTPROVIDED is exempt, as senders use it when no reference exists). | Give each transaction a distinct EndToEndId. |
| MXV022 | error | iso20022-base | pacs.008,pacs.009 | UETR is a valid UUID | PmtId/UETR, when present, is a hyphenated UUID (gpi tracking). | Generate a fresh UUID for the UETR. |
| MXV023 | error | iso20022-base | all | Remittance information length | Each RmtInf/Ustrd entry is at most 140 characters. | Shorten the unstructured remittance text to 140 characters. |
| MXV024 | error | iso20022-base | pain.001,pacs.008,pacs.009 | EndToEndId present, max 35 characters | PmtId/EndToEndId is present, non-empty and at most 35 characters. | Set EndToEndId (or NOTPROVIDED) for every transaction. |
| MXV025 | error | iso20022-base | pacs.002,pain.002 | Status code is a known code | GrpSts / PmtInfSts / TxSts, when present, is in the documented status-code subset (ACCP, ACSC, ACSP, ACTC, PART, PDNG, RCVD, RJCT). A receiver cannot act on a status it does not recognise. | Use a recognised status code; see docs/rules.md for the subset. |
| MXV026 | error | mxscope-business-rules | pacs.002,pain.002 | Rejected status carries a reason | Any status of RJCT (group, payment-information or transaction level) carries StsRsnInf/Rsn/Cd. A rejection without a reason code cannot be repaired or explained to the customer. | Add StsRsnInf with a reason code, e.g. AC01 (incorrect account number) or MD07. |
| MXV027 | error | mxscope-business-rules | pacs.002,pain.002 | Status report references the original message | OrgnlGrpInfAndSts carries both OrgnlMsgId and OrgnlMsgNmId, so the status can be matched to the message it reports on. | Set OrgnlMsgId and OrgnlMsgNmId (e.g. pacs.008.001.08) from the original message. |
| MXV028 | error | mxscope-business-rules | pacs.002,pain.002 | Transaction status references the original transaction | Each TxInfAndSts carries OrgnlEndToEndId, the end-to-end reference of the transaction being reported on. | Copy OrgnlEndToEndId from the original transaction. |
| MXV029 | error | mxscope-business-rules | pacs.009 | Instructing and instructed agent BICs present | Each pacs.009 transaction identifies InstgAgt and InstdAgt by BICFI; an FI-to-FI transfer without both agents cannot be routed. | Provide InstgAgt and InstdAgt BICFIs (format checked by MXV017). |
| MXV030 | error | mxscope-business-rules | pacs.009 | Cover payment carries underlying debtor and creditor | A pacs.009 COV (UndrlygCstmrCdtTrf present) names the underlying customer debtor and creditor; the cover exists to fund that customer payment, and screening needs both names. A pacs.009 without an underlying transfer is a core FI transfer, reported as variant "core", and this rule does not apply. | Populate UndrlygCstmrCdtTrf/Dbtr/Nm and Cdtr/Nm. |
| MXV031 | error | mxscope-business-rules | camt.053,camt.054 | Account identification present | Each statement/notification identifies its account (Acct/Id, IBAN or other identification). An IBAN, when used, is validated by MXV015/MXV016. | Provide Acct/Id/IBAN (preferred) or Acct/Id/Othr/Id. |
| MXV032 | error | iso20022-base | camt.053,camt.054 | Statement/notification ID present | Each Stmt (camt.053) / Ntfctn (camt.054) carries an Id so it can be referenced, sequenced and de-duplicated. | Set the statement/notification Id. |
| MXV033 | error | iso20022-base | camt.053,camt.054 | Balance type code is a known code | Bal/Tp/CdOrPrtry/Cd is in the documented balance-type subset (OPBD, CLBD, ITBD, ITAV, CLAV, FWAV, PRCD, XPCD). | Use a recognised balance type code, e.g. OPBD or CLBD. |
| MXV034 | error | iso20022-base | camt.053,camt.054 | Credit/debit indicator is CRDT or DBIT | Every CdtDbtInd on entries and balances is CRDT or DBIT; the sign of every amount in a statement hangs off this code. | Set CdtDbtInd to CRDT (credit) or DBIT (debit). |
| MXV035 | error | iso20022-base | camt.053,camt.054 | Entry amount present and greater than zero | Each Ntry/Amt is present, numeric and > 0; direction comes from CdtDbtInd, never from a negative amount. | Set a positive entry amount and the correct CdtDbtInd. |
| MXV036 | error | iso20022-base | camt.053,camt.054 | Booking date is parseable | Ntry/BookgDt (Dt or DtTm), when present, is a valid ISO date. Absence is not judged: booking date is optional in the definitions, an unparseable one is never legitimate. | Set BookgDt/Dt to e.g. 2026-12-20. |
| MXV037 | error | mxscope-business-rules | camt.053 | Statement balances reconcile (accounting equation) | When a camt.053 statement carries OPBD and CLBD balances and entries in one currency: signed CLBD = signed OPBD + credits − debits, exactly, with Decimal arithmetic. Signs come from CdtDbtInd on balances and entries alike (a DBIT opening balance is an overdraft). | Recompute the closing balance from opening balance and entries; a break means a missing or duplicated entry. |
| MXV038 | error | mxscope-business-rules | camt.053 | Entry count matches transaction summary | TxsSummry/TtlNtries/NbOfNtries, when present, equals the number of Ntry elements in the statement. | Set NbOfNtries to the actual entry count, or omit the summary. |
| MXV039 | error | epc-sct-2025-v1.2 | profile:sepa,sepa-instant (pain.001,pacs.008,pacs.009) | SEPA profile: currency is EUR | Under the sepa / sepa-instant profiles every transaction amount is in EUR; SEPA schemes settle in euro only. | Convert the payment to EUR or validate under the correct profile. |
| MXV040 | error | epc-sct-2025-v1.2 | profile:sepa,sepa-instant (pain.001,pacs.008,pacs.009) | SEPA profile: charges are SLEV | Under the sepa / sepa-instant profiles ChrgBr, when present, is SLEV (charges follow service level; the SEPA rulebooks mandate shared/SLEV charging, never DEBT/CRED/SHAR). | Set ChrgBr to SLEV. |
| MXV041 | error | epc-sct-2025-v1.2 | profile:sepa,sepa-instant (pain.001,pacs.008) | SEPA profile: accounts are IBAN-identified | Under the sepa / sepa-instant profiles debtor and creditor accounts are identified by IBAN; other identification (Othr) is not routable in SEPA. | Replace Othr account identification with the account IBAN. |
| MXV042 | warning | epc-sct-2025-v1.2 | profile:sepa (pain.001,pacs.008) | SEPA profile: service level SEPA present | Under the sepa profile, PmtTpInf/SvcLvl/Cd = SEPA is expected; its absence is a warning because some channels imply SEPA by context rather than stating it. | Add SvcLvl/Cd = SEPA, or confirm the channel implies it. |
| MXV043 | error | epc-sct-inst-2025-v1.2 | profile:sepa-instant (pain.001,pacs.008) | SEPA Instant profile: instant instrument present | Under the sepa-instant profile the message declares instant processing: LclInstrm/Cd = INST or SvcLvl/Cd = INST. Without it the payment is not an SCT Inst payment, whatever the sender intended. | Add LclInstrm/Cd = INST (and SvcLvl/Cd = SEPA). |
| MXV044 | error | swift-cbpr-plus | profile:cross-border (pacs.008) | Cross-border profile: UETR present on pacs.008 | Under the cross-border profile every pacs.008 transaction carries a UETR (SWIFT gpi tracking reference); format is checked by MXV022. | Generate a UETR UUID per transaction. |
| MXV045 | error | swift-cbpr-plus | profile:cross-border (pacs.008) | Cross-border profile: agent BICs present | Under the cross-border profile debtor and creditor agents are identified by BICFI; correspondent routing and screening need both ends named. | Provide DbtrAgt and CdtrAgt BICFIs. |
| MXV046 | error | swift-cbpr-plus | profile:cross-border (pain.001,pacs.008,pacs.009) | Cross-border profile: charges are not SLEV | Under the cross-border profile ChrgBr is not SLEV; SLEV is a SEPA service-level convention and is meaningless (and rejected) in correspondent banking, where DEBT/CRED/SHAR apply. | Use DEBT, CRED or SHAR for cross-border charges. |
| MXV047 | error | epc-address-guidance | pain.001,pacs.008,pacs.009 | Structured/hybrid address carries town and country | A postal address that uses structured elements (fully structured: TwnNm + Ctry, no AdrLine; hybrid: TwnNm + Ctry plus AdrLine) carries both TwnNm and Ctry. Those two elements are the mandatory core that makes an address structured or hybrid rather than unstructured free text. | Add PstlAdr/TwnNm and PstlAdr/Ctry, or send a fully unstructured address (AdrLine only) where the scheme still accepts it. |
| MXV048 | error | iso20022-base | pain.001,pacs.008,pacs.009 | Address country is an ISO 3166-1 alpha-2 code | PstlAdr/Ctry, when present, is a two-letter upper-case ISO 3166-1 alpha-2 country code (e.g. DE, NL, FR). | Use the alpha-2 country code, e.g. DE not DEU or Germany. |
| MXV049 | error | epc-address-guidance | pain.001,pacs.008,pacs.009 | Hybrid address line limits | A hybrid address (TwnNm + Ctry + AdrLine, available since Nov 2025) carries at most 2 AdrLine elements of at most 70 characters each. More lines, or longer lines, are neither hybrid nor structured and will be rejected or truncated downstream. | Keep at most 2 AdrLine entries of 70 characters; move town and country into TwnNm/Ctry. |
| MXV050 | warning | epc-address-guidance | profile:sepa,sepa-instant,cross-border (pain.001,pacs.008,pacs.009) | Fully unstructured address under a scheme profile | Under the sepa / sepa-instant / cross-border profiles, a fully unstructured postal address (AdrLine only, no TwnNm/Ctry) earns a warning. Removal of unstructured addresses was planned for 14 Nov 2026 (SWIFT CBPR+) / 15 Nov 2026 (EPC) but has been deferred with no new end date as of Dec 2026, so it is still accepted — hence warning, not error. It will not stay that way. | Migrate to a hybrid address (TwnNm + Ctry + up to 2 AdrLine) or a fully structured address before a new removal date lands. |
| MXV051 | warning | epc-address-guidance | pain.001,pacs.008,pacs.009 | Town name duplicated in address lines | The TwnNm value does not also appear verbatim inside an AdrLine of the same address. Duplication is the classic hybrid-migration leftover: the town was copied into the structured element but never removed from the free text, and screening/address matching then sees it twice. | Remove the town name from AdrLine; it belongs in TwnNm only. |
| MXV052 | error | swift-cbpr-plus | profile:cross-border (pacs.008,pacs.009,pacs.002) | CBPR+ profile: one transaction per message | Under the cross-border (SWIFT CBPR+) profile, pacs.008, pacs.009 and pacs.002 carry exactly one transaction. CBPR+ is a single-transaction usage guideline: batching belongs to domestic/SEPA clearing, not correspondent chains. | Split the message so each pacs.008/pacs.009/pacs.002 carries one transaction. |
| MXV053 | error | swift-cbpr-plus | profile:cross-border (pacs.008,pacs.009) | CBPR+ profile: UETR is lower-case UUIDv4 | Under the cross-border (SWIFT CBPR+) profile, a UETR is a lower-case UUID version 4 (version nibble 4, variant 8/9/a/b), unchanged across hops. Upper-case or non-v4 UUIDs break gpi tracking matching even though they parse as UUIDs (MXV022). | Regenerate the UETR as a lower-case UUIDv4 and keep it identical on every leg. |

## Documented subsets

- **Currencies (MXV010/MXV012):** AED, AUD, BHD, BRL, CAD, CHF, CNY, CZK,
  DKK, EUR, GBP, HKD, HUF, INR, JPY, KRW, KWD, MXN, NOK, NZD, OMR, PLN,
  SAR, SEK, SGD, USD, ZAR — with minor-unit exponents (JPY/KRW 0,
  BHD/KWD/OMR 3, the rest 2). Source of truth: `reference.py`.
- **IBAN country lengths (MXV015):** AT, BE, CH, CZ, DE, DK, ES, FI, FR,
  GB, GR, HU, IE, IT, NL, NO, PL, PT, SE. IBANs from other countries are
  still format- and mod-97-checked; only the length is not judged.
- **Status codes (MXV025):** ACCP, ACSC, ACSP, ACTC, PART, PDNG, RCVD,
  RJCT. Unlike currencies, an unknown status is an *error*: a receiver
  cannot act on a status it does not recognise.
- **Balance types (MXV033):** OPBD, CLBD, ITBD, ITAV, CLAV, FWAV, PRCD,
  XPCD.
- **Postal-address forms (MXV047–MXV051):** structured (TwnNm + Ctry, no
  AdrLine), hybrid (TwnNm + Ctry + ≤2 AdrLine × 70 characters, since
  Nov 2025), fully unstructured (AdrLine only; removal planned
  Nov 2026, deferred with no new date — warning MXV050, not error).
  See [rulebooks.md](rulebooks.md).

These subsets are deliberate: embedding a partial registry and warning on
the unknown is honest; pretending to embed the full ISO registries is not.
Extending a subset is a one-line change in `reference.py` plus a test.
