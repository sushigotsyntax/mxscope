# Rule catalogue

Every finding this tool can report, with its stable ID. IDs never change
meaning; new rules get new IDs (see [ADR 0002](adr/0002-rule-catalogue-as-data.md)).
A test (`tests/test_catalogue.py`) asserts this table, the catalogue in
`src/mx_message_validator/rules.py`, and the check functions stay in sync.

**Severity policy:** *error* = the message would be rejected or misrouted,
or breaks a stated business rule; only errors make a message invalid and
drive CLI exit code 1. *warning* = suspicious but possibly legitimate
(clock skew, a date already past, a currency outside the documented subset).

| ID | Severity | Applies to | Rule | What is checked | Remediation |
|---|---|---|---|---|---|
| MXV001 | error | all | XML is well-formed | The input parses as a single XML document. | Fix the XML syntax error at the reported line/column and resend. |
| MXV002 | error | all | No DOCTYPE or ENTITY declarations | DOCTYPE/ENTITY declarations are rejected before parsing to prevent XXE and entity-expansion (billion-laughs) attacks. ISO 20022 messages never need a DTD. | Remove the DOCTYPE declaration; send plain XML without entities. |
| MXV003 | error | all | Supported message type and version | The root namespace identifies a supported message definition (pain.001.001.09 or pacs.008.001.08 in v1). | Send a supported message version, or extend SUPPORTED_MESSAGES with tests before accepting a new one. |
| MXV004 | error | all | Group header MsgId present, max 35 characters | GrpHdr/MsgId is present, non-empty and at most 35 characters (Max35Text). It is the sender's unique message reference. | Set GrpHdr/MsgId to a unique reference of 1-35 characters. |
| MXV005 | error | all | CreDtTm present and parseable | GrpHdr/CreDtTm is present and a valid ISO 8601 date-time. | Set GrpHdr/CreDtTm to e.g. 2026-12-21T09:30:00+01:00. |
| MXV006 | warning | all | CreDtTm is not in the future | GrpHdr/CreDtTm is not more than 5 minutes ahead of the validator's clock (tolerance for sender clock skew). Warning, not error, because the sender's clock may legitimately differ. | Check the sending system's clock and timezone offset. |
| MXV007 | error | all | NbOfTxs matches the transaction count | GrpHdr/NbOfTxs is a positive integer equal to the number of CdtTrfTxInf elements in the message. | Set NbOfTxs to the actual number of transactions. |
| MXV008 | error | all | CtrlSum equals the sum of amounts | When GrpHdr/CtrlSum is present it equals the sum of instructed (pain.001) / interbank settlement (pacs.008) amounts, compared exactly with Decimal arithmetic. | Recompute CtrlSum from the transaction amounts, or omit it. |
| MXV009 | error | all | Amount present and greater than zero | Each transaction amount (InstdAmt / IntrBkSttlmAmt) is present, numeric and > 0. | Set a positive amount for every transaction. |
| MXV010 | error | all | Amount decimal places fit the currency | The amount has no more decimal places than the currency's minor-unit exponent (EUR/USD 2, JPY/KRW 0, KWD/BHD/OMR 3). | Round the amount to the currency's decimal places. |
| MXV011 | error | all | Currency code format | The Ccy attribute is a three-letter upper-case code. | Use an ISO 4217 alphabetic code, e.g. EUR. |
| MXV012 | warning | all | Currency is in the known subset | The currency is in this tool's documented ISO 4217 subset. Warning only: a real currency outside the subset is not an error. | Verify the code; if it is a genuine ISO 4217 currency, extend the subset in reference.py. |
| MXV013 | error | all | Debtor name present, max 140 characters | Dbtr/Nm is present, non-empty and at most 140 characters. | Provide the debtor's name (max 140 characters). |
| MXV014 | error | all | Creditor name present, max 140 characters | Cdtr/Nm is present, non-empty and at most 140 characters. | Provide the creditor's name (max 140 characters). |
| MXV015 | error | all | IBAN format and country length | Each IBAN matches the ISO 13616 format and, for countries in the documented subset, the registry length for that country. | Correct the IBAN; check country code and total length. |
| MXV016 | error | all | IBAN mod-97 checksum | Each IBAN passes the ISO 13616 mod-97 check (remainder 1). | Re-check the IBAN digits; the check digits do not match. |
| MXV017 | error | all | BIC format | Each BICFI present matches ISO 9362 format: 4-letter institution, 2-letter country, 2-character location, optional 3-char branch. | Correct the BIC, e.g. DEUTDEFF or DEUTDEFF500. |
| MXV018 | error | all | Charge bearer is a valid code | ChrgBr, when present, is one of DEBT, CRED, SHAR, SLEV. | Use DEBT, CRED, SHAR or SLEV. |
| MXV019 | error | pain.001 | Requested execution date present and parseable | Each PmtInf has ReqdExctnDt (Dt or DtTm) with a valid date. | Set ReqdExctnDt/Dt to e.g. 2027-01-15. |
| MXV020 | warning | pain.001 | Requested execution date is not in the past | ReqdExctnDt is today or later. Warning, not error: a past date is typically executed immediately rather than rejected, but it usually signals a stale instruction. | Confirm the execution date, or move it to a future business day. |
| MXV021 | error | all | EndToEndId unique within the message | No EndToEndId value repeats within one message (the literal NOTPROVIDED is exempt, as senders use it when no reference exists). | Give each transaction a distinct EndToEndId. |
| MXV022 | error | pacs.008 | UETR is a valid UUID | PmtId/UETR, when present, is a hyphenated UUID (gpi tracking). | Generate a fresh UUID for the UETR. |
| MXV023 | error | all | Remittance information length | Each RmtInf/Ustrd entry is at most 140 characters. | Shorten the unstructured remittance text to 140 characters. |
| MXV024 | error | all | EndToEndId present, max 35 characters | PmtId/EndToEndId is present, non-empty and at most 35 characters. | Set EndToEndId (or NOTPROVIDED) for every transaction. |

## Documented subsets

- **Currencies (MXV010/MXV012):** AED, AUD, BHD, BRL, CAD, CHF, CNY, CZK,
  DKK, EUR, GBP, HKD, HUF, INR, JPY, KRW, KWD, MXN, NOK, NZD, OMR, PLN,
  SAR, SEK, SGD, USD, ZAR — with minor-unit exponents (JPY/KRW 0,
  BHD/KWD/OMR 3, the rest 2). Source of truth: `reference.py`.
- **IBAN country lengths (MXV015):** AT, BE, CH, CZ, DE, DK, ES, FI, FR,
  GB, GR, HU, IE, IT, NL, NO, PL, PT, SE. IBANs from other countries are
  still format- and mod-97-checked; only the length is not judged.

These subsets are deliberate: embedding a partial registry and warning on
the unknown is honest; pretending to embed the full ISO registries is not.
Extending a subset is a one-line change in `reference.py` plus a test.
