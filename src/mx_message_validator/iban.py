"""IBAN (ISO 13616) format, length and mod-97 checksum checks."""

from __future__ import annotations

import re

from .reference import IBAN_LENGTHS

_IBAN_RE = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]+$")


def normalise(iban: str) -> str:
    """Remove grouping spaces and upper-case, as senders often print IBANs."""
    return "".join(iban.split()).upper()


def has_valid_format(iban: str) -> bool:
    """Country code + 2 check digits + alphanumeric BBAN, 15-34 chars."""
    value = normalise(iban)
    return 15 <= len(value) <= 34 and bool(_IBAN_RE.match(value))


def expected_length(iban: str) -> int | None:
    """Registry length for the IBAN's country, or None if outside subset."""
    return IBAN_LENGTHS.get(normalise(iban)[:2])


def has_valid_length(iban: str) -> bool:
    """True if length matches the registry subset (or country unknown)."""
    expected = expected_length(iban)
    return expected is None or len(normalise(iban)) == expected


def mod97(iban: str) -> int:
    """ISO 13616 mod-97 remainder; a valid IBAN yields exactly 1."""
    value = normalise(iban)
    rearranged = value[4:] + value[:4]
    # Convert letters A=10..Z=35, then take the remainder in chunks so we
    # never depend on big-int behaviour for a 34-character IBAN.
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    remainder = 0
    for i in range(0, len(digits), 7):
        remainder = int(str(remainder) + digits[i : i + 7]) % 97
    return remainder


def has_valid_checksum(iban: str) -> bool:
    return has_valid_format(iban) and mod97(iban) == 1
