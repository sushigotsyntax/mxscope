"""Command-line interface.

Exit codes: 0 = every file valid (warnings allowed),
1 = at least one file has error-severity findings,
2 = usage or I/O error (missing file, oversized input, bad arguments).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import uuid
from pathlib import Path

from .models import Severity, ValidationResult
from .reference import PROFILE_CHOICES
from .validator import MAX_MESSAGE_BYTES, validate_bytes

logger = logging.getLogger("mx_message_validator")


class _JsonLogFormatter(logging.Formatter):
    """One JSON object per log line, for machine consumption."""

    def __init__(self, run_id: str) -> None:
        super().__init__()
        self.run_id = run_id

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "run_id": self.run_id,
            "event": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload)


def _configure_logging(verbose: bool) -> str:
    run_id = str(uuid.uuid4())
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_JsonLogFormatter(run_id))
    logger.handlers = [handler]
    logger.setLevel(logging.INFO if verbose else logging.WARNING)
    logger.propagate = False
    return run_id


def _render_text(results: list[ValidationResult]) -> str:
    lines: list[str] = []
    for result in results:
        status = "VALID" if result.valid else "INVALID"
        type_label = result.message_type or "unrecognised message"
        lines.append(f"{result.source}: {status} ({type_label})")
        profile_note = (
            "auto-detected" if result.profile_source == "auto" else "explicit"
        )
        variant_note = f", variant: {result.variant}" if result.variant else ""
        lines.append(
            f"  Profile: {result.profile} ({profile_note}){variant_note}"
        )
        if result.validated_against:
            lines.append(
                "  Validated against: "
                + " · ".join(result.validated_against)
            )
        for severity in (Severity.ERROR, Severity.WARNING):
            group = [f for f in result.findings if f.severity is severity]
            if not group:
                continue
            lines.append(f"  {severity.value.upper()}S ({len(group)}):")
            for finding in group:
                source_note = (
                    f" · {finding.source}"
                    if finding.source not in (
                        "iso20022-base", "mxscope-business-rules")
                    else ""
                )
                lines.append(
                    f"    [{finding.rule_id}{source_note}] "
                    f"{finding.location}"
                )
                lines.append(f"      {finding.message}")
                lines.append(f"      Fix: {finding.remediation}")
        lines.append(
            f"  Summary: {result.error_count} error(s), "
            f"{result.warning_count} warning(s)"
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mxscope",
        description=(
            "MXscope: validate ISO 20022 (MX) messages — pain.001, "
            "pain.002, pain.008, pacs.002, pacs.004, pacs.008, "
            "pacs.009 (incl. COV), pacs.028, camt.052, camt.053, "
            "camt.054 — against a documented business-rule "
            "catalogue with scheme profiles (generic / SEPA / SEPA "
            "Instant / cross-border)."
        ),
    )
    parser.add_argument("files", nargs="+", help="XML message file(s) to validate")
    parser.add_argument(
        "--profile", choices=PROFILE_CHOICES, default="auto",
        help="scheme rulebook to apply (default: auto-detect from "
             "message signals; see docs/message-map.md)",
    )
    parser.add_argument(
        "--format", choices=("text", "json"), default="text",
        help="output format (default: text)",
    )
    parser.add_argument(
        "--max-bytes", type=int, default=MAX_MESSAGE_BYTES,
        help=f"reject inputs larger than this (default: {MAX_MESSAGE_BYTES})",
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="emit structured JSON logs to stderr",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _configure_logging(args.verbose)

    results: list[ValidationResult] = []
    io_error = False
    for name in args.files:
        path = Path(name)
        try:
            data = path.read_bytes()
        except OSError as exc:
            print(f"error: cannot read {name}: {exc.strerror or exc}", file=sys.stderr)
            io_error = True
            continue
        try:
            result = validate_bytes(
                data, source=name, max_bytes=args.max_bytes,
                profile=args.profile,
            )
        except ValueError as exc:
            print(f"error: {name}: {exc}", file=sys.stderr)
            io_error = True
            continue
        logger.info(
            "validation_completed",
            extra={"fields": {
                "file": name,
                "message_type": result.message_type,
                "profile": result.profile,
                "profile_source": result.profile_source,
                "variant": result.variant,
                "validated_against": result.validated_against,
                "mxscope_version": result.mxscope_version,
                "valid": result.valid,
                "errors": result.error_count,
                "warnings": result.warning_count,
            }},
        )
        results.append(result)

    if results:
        if args.format == "json":
            print(json.dumps(
                {"files": [r.to_dict() for r in results]}, indent=2
            ))
        else:
            print(_render_text(results))

    if io_error:
        return 2
    if any(not result.valid for result in results):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
