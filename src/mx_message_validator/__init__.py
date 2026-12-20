"""MXscope: business-rule validation for ISO 20022 MX messages."""

from .models import Finding, Severity, ValidationResult
from .rules import RULES, RULES_BY_ID, Rule
from .reference import PROFILES
from .rulebooks import RULEBOOKS, MXSCOPE_VERSION, Rulebook
from .validator import detect_profile, validate_bytes, validate_text

__version__ = MXSCOPE_VERSION

__all__ = [
    "Finding",
    "PROFILES",
    "detect_profile",
    "RULEBOOKS",
    "RULES",
    "RULES_BY_ID",
    "Rule",
    "Rulebook",
    "Severity",
    "ValidationResult",
    "validate_bytes",
    "validate_text",
    "__version__",
]
