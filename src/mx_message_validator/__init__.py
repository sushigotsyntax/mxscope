"""MXscope: business-rule validation for ISO 20022 MX messages."""

from .models import Finding, Severity, ValidationResult
from .rules import RULES, RULES_BY_ID, Rule
from .reference import PROFILES
from .validator import detect_profile, validate_bytes, validate_text

__version__ = "0.2.0"

__all__ = [
    "Finding",
    "PROFILES",
    "detect_profile",
    "RULES",
    "RULES_BY_ID",
    "Rule",
    "Severity",
    "ValidationResult",
    "validate_bytes",
    "validate_text",
    "__version__",
]
