"""Reference data used by the rule catalogue.

Deliberately a *documented subset*, not a claim to embed the full
ISO 4217 / IBAN registry.  Unknown-but-well-formed values are reported
as warnings (currency) so the subset can grow without false errors.
"""

from __future__ import annotations

# ISO 4217 alphabetic code -> minor-unit exponent (decimal places).
# Subset covering the currencies most relevant to SEPA / SWIFT MX work
# plus a few zero- and three-decimal currencies that exercise MXV010.
CURRENCY_EXPONENTS: dict[str, int] = {
    "AED": 2, "AUD": 2, "BHD": 3, "BRL": 2, "CAD": 2, "CHF": 2,
    "CNY": 2, "CZK": 2, "DKK": 2, "EUR": 2, "GBP": 2, "HKD": 2,
    "HUF": 2, "INR": 2, "JPY": 0, "KRW": 0, "KWD": 3, "MXN": 2,
    "NOK": 2, "NZD": 2, "OMR": 3, "PLN": 2, "SAR": 2, "SEK": 2,
    "SGD": 2, "USD": 2, "ZAR": 2,
}

# IBAN total length by country code (ISO 13616 registry, subset).
# An IBAN whose country is outside this subset is checked for format
# and mod-97 only; its length is not judged (see MXV015).
IBAN_LENGTHS: dict[str, int] = {
    "AT": 20, "BE": 16, "CH": 21, "CZ": 24, "DE": 22, "DK": 18,
    "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GR": 27, "HU": 28,
    "IE": 22, "IT": 27, "NL": 18, "NO": 15, "PL": 28, "PT": 25,
    "SE": 24,
}

# ISO 20022 ChargeBearerType1Code enumeration.
CHARGE_BEARERS: frozenset[str] = frozenset({"DEBT", "CRED", "SHAR", "SLEV"})

# Transaction/group status codes (ExternalPaymentTransactionStatus /
# group status subset) recognised by MXV025.  Documented subset: the
# codes a status report in the SEPA / SWIFT gpi world actually carries.
# Unknown codes are errors here (unlike currencies) because a receiver
# cannot act on a status it does not recognise.
STATUS_CODES: frozenset[str] = frozenset({
    "ACCP",  # accepted customer profile check
    "ACSC",  # accepted settlement completed (credited)
    "ACSP",  # accepted settlement in process
    "ACTC",  # accepted technical validation
    "PART",  # partially accepted (group / payment-information level)
    "PDNG",  # pending
    "RCVD",  # received
    "RJCT",  # rejected (must carry a reason, MXV026)
})

# camt balance type codes (BalanceType12Code subset) recognised by
# MXV033.  OPBD/CLBD are the pair the accounting equation (MXV037) uses.
BALANCE_TYPES: frozenset[str] = frozenset({
    "OPBD",  # opening booked
    "CLBD",  # closing booked
    "ITBD",  # interim booked
    "ITAV",  # interim available
    "CLAV",  # closing available
    "FWAV",  # forward available
    "PRCD",  # previously closed booked
    "XPCD",  # expected
})

# Direct-debit sequence types (pain.008 SeqTp): first/recurring/final/
# one-off collection under a mandate.
SEQUENCE_TYPES: frozenset[str] = frozenset({"FRST", "RCUR", "FNAL", "OOFF"})

# Credit/debit indicator enumeration (camt entries and balances).
CREDIT_DEBIT_INDICATORS: frozenset[str] = frozenset({"CRDT", "DBIT"})

# Scheme profiles: the same message definition under different
# rulebooks (see docs/message-map.md and ADR 0004).  "auto" is a
# detection request, not a profile; the applied profile is always one
# of PROFILES.
PROFILES: tuple[str, ...] = ("generic", "sepa", "sepa-instant", "cross-border")
PROFILE_CHOICES: tuple[str, ...] = ("auto",) + PROFILES

# Supported message definitions: namespace -> (message type, root child).
# Exactly one version per message type; anything else is reported by
# MXV003 rather than silently half-validated.  See docs/adr/0001.
SUPPORTED_MESSAGES: dict[str, tuple[str, str]] = {
    "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09": (
        "pain.001.001.09",
        "CstmrCdtTrfInitn",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pain.002.001.10": (
        "pain.002.001.10",
        "CstmrPmtStsRpt",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pacs.002.001.10": (
        "pacs.002.001.10",
        "FIToFIPmtStsRpt",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08": (
        "pacs.008.001.08",
        "FIToFICstmrCdtTrf",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pacs.009.001.08": (
        "pacs.009.001.08",
        "FIToFIFinInstnCdtTrf",
    ),
    "urn:iso:std:iso:20022:tech:xsd:camt.053.001.08": (
        "camt.053.001.08",
        "BkToCstmrStmt",
    ),
    "urn:iso:std:iso:20022:tech:xsd:camt.054.001.08": (
        "camt.054.001.08",
        "BkToCstmrDbtCdtNtfctn",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pacs.004.001.10": (
        "pacs.004.001.10",
        "PmtRtr",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pain.008.001.08": (
        "pain.008.001.08",
        "CstmrDrctDbtInitn",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pacs.028.001.03": (
        "pacs.028.001.03",
        "FIToFIPmtStsReq",
    ),
    "urn:iso:std:iso:20022:tech:xsd:camt.052.001.08": (
        "camt.052.001.08",
        "BkToCstmrAcctRpt",
    ),
}
