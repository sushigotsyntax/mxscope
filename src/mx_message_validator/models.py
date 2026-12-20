"""Data model for validation findings and results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Finding:
    """One rule violation (or warning) at one location in a message."""

    rule_id: str
    severity: Severity
    location: str  # XPath-ish path, e.g. /Document/.../CdtTrfTxInf[2]/Cdtr/Nm
    message: str
    remediation: str
    # Rulebook the rule comes from (registry ID, see rulebooks.py):
    # iso20022-base / swift-cbpr-plus / epc-* / mxscope-business-rules.
    source: str = "mxscope-business-rules"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass
class ValidationResult:
    """Outcome of validating a single message."""

    source: str
    message_type: str | None  # e.g. "pain.001.001.09"; None if unrecognised
    findings: list[Finding] = field(default_factory=list)
    # Scheme profile actually applied (generic/sepa/sepa-instant/
    # cross-border) and whether it was auto-detected or explicit.
    profile: str = "generic"
    profile_source: str = "auto"  # "auto" | "explicit"
    # Message variant where the definition has named flavours,
    # e.g. pacs.009 "COV" (cover) vs "core".  None otherwise.
    variant: str | None = None
    # Rulebook provenance: labels + registry entries the verdict was
    # validated against (see rulebooks.py / docs/rulebooks.md).
    validated_against: list[str] = field(default_factory=list)
    rulebooks: list[dict] = field(default_factory=list)
    mxscope_version: str = ""

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity is Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity is Severity.WARNING)

    @property
    def valid(self) -> bool:
        """Valid means: no error-severity findings. Warnings may exist."""
        return self.error_count == 0

    def to_dict(self) -> dict:
        return {
            "file": self.source,
            "message_type": self.message_type,
            "profile": self.profile,
            "profile_source": self.profile_source,
            "variant": self.variant,
            "validated_against": self.validated_against,
            "rulebooks": self.rulebooks,
            "mxscope_version": self.mxscope_version,
            "valid": self.valid,
            "summary": {
                "errors": self.error_count,
                "warnings": self.warning_count,
            },
            "findings": [f.to_dict() for f in self.findings],
        }
