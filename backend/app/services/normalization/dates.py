"""Deterministic date normalizer with explicit ambiguity detection."""

from __future__ import annotations

import re
from datetime import date, datetime

from app.services.normalization.models import NormalizationStatus

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_NUMERIC_SLASH_DOT_RE = re.compile(r"^(\d{1,2})([./-])(\d{1,2})\2(\d{4})$")
_MONTH_NAME_FORMATS = (
    ("%d-%b-%Y", "month_name_d_b_y"),
    ("%d %b %Y", "month_name_d_space_b_y"),
    ("%d-%B-%Y", "month_name_d_B_y"),
    ("%d %B %Y", "month_name_d_space_B_y"),
    ("%b %d, %Y", "month_name_b_d_y"),
    ("%B %d, %Y", "month_name_B_d_y"),
)


def normalize_date(
    raw: str | None,
    *,
    date_format: str | None = None,
) -> tuple[date | None, NormalizationStatus, str | None, str | None, str | None]:
    """Normalize a raw date string into a Python date without guessing ambiguous inputs."""
    if raw is None or not raw.strip():
        return None, "empty", None, None, "empty_value"

    cleaned = " ".join(raw.strip().split())

    # 1. Explicit format hint takes priority when supplied
    if date_format:
        try:
            parsed = datetime.strptime(cleaned, date_format).date()
            return parsed, "normalized", None, None, f"explicit:{date_format}"
        except ValueError:
            return (
                None,
                "error",
                "INVALID_DATE",
                f"Value '{cleaned}' does not match expected date format '{date_format}'.",
                f"explicit:{date_format}",
            )

    # 2. ISO-8601 date (YYYY-MM-DD)
    iso_match = _ISO_DATE_RE.match(cleaned)
    if iso_match:
        try:
            parsed = date.fromisoformat(cleaned)
            return parsed, "normalized", None, None, "iso_date"
        except ValueError:
            return (
                None,
                "error",
                "INVALID_DATE",
                f"Invalid calendar date '{cleaned}'.",
                "iso_date",
            )

    # 3. Excel / ISO-8601 datetime string (e.g. 2026-12-01T00:00:00)
    if "T" in cleaned or (" " in cleaned and ":" in cleaned):
        try:
            parsed_dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            return parsed_dt.date(), "normalized", None, None, "iso_datetime"
        except ValueError:
            pass

    # 4. Unambiguous month-name formats
    for fmt, rule_name in _MONTH_NAME_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, fmt).date()
            return parsed, "normalized", None, None, rule_name
        except ValueError:
            continue

    # 5. Numeric DD/MM/YYYY vs MM/DD/YYYY (never guess when both parts <= 12 and distinct)
    num_match = _NUMERIC_SLASH_DOT_RE.match(cleaned)
    if num_match:
        part1 = int(num_match.group(1))
        part2 = int(num_match.group(3))
        year = int(num_match.group(4))

        if part1 > 12 and part2 <= 12:
            try:
                return date(year, part2, part1), "normalized", None, None, "inferred_dmy"
            except ValueError:
                return None, "error", "INVALID_DATE", f"Invalid calendar date '{cleaned}'.", "inferred_dmy"

        if part2 > 12 and part1 <= 12:
            try:
                return date(year, part1, part2), "normalized", None, None, "inferred_mdy"
            except ValueError:
                return None, "error", "INVALID_DATE", f"Invalid calendar date '{cleaned}'.", "inferred_mdy"

        if part1 == part2 and 1 <= part1 <= 12:
            try:
                return date(year, part1, part2), "normalized", None, None, "equal_day_month"
            except ValueError:
                return None, "error", "INVALID_DATE", f"Invalid calendar date '{cleaned}'.", "equal_day_month"

        if 1 <= part1 <= 12 and 1 <= part2 <= 12:
            return (
                None,
                "ambiguous",
                "AMBIGUOUS_DATE",
                f"Date '{cleaned}' is ambiguous between DD/MM/YYYY and MM/DD/YYYY; specify a date format.",
                "ambiguous_dmy_mdy",
            )

        return None, "error", "INVALID_DATE", f"Invalid calendar date '{cleaned}'.", "invalid_parts"

    return (
        None,
        "error",
        "UNSUPPORTED_DATE_FORMAT",
        f"Unsupported date format for value '{cleaned}'.",
        "unsupported",
    )
