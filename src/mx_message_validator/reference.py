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

# Supported message definitions: namespace -> (message type, root child).
# Exactly one version per message type in v1; anything else is reported
# by MXV003 rather than silently half-validated.  See docs/adr/0001.
SUPPORTED_MESSAGES: dict[str, tuple[str, str]] = {
    "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09": (
        "pain.001.001.09",
        "CstmrCdtTrfInitn",
    ),
    "urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08": (
        "pacs.008.001.08",
        "FIToFICstmrCdtTrf",
    ),
}
