"""mx-message-validator: business-rule validation for ISO 20022 MX payments."""

from .models import Finding, Severity, ValidationResult
from .rules import RULES, RULES_BY_ID, Rule
from .validator import validate_bytes, validate_text

__version__ = "0.1.0"

__all__ = [
    "Finding",
    "RULES",
    "RULES_BY_ID",
    "Rule",
    "Severity",
    "ValidationResult",
    "validate_bytes",
    "validate_text",
    "__version__",
]
