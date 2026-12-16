"""Decimal-only financial numeric and integer normalizers (no binary float)."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from app.services.normalization.models import DecimalFormatHint, NormalizationStatus

_MAX_INTEGER_BOUND = Decimal("100000000000000")  # 10^14 -> fits Numeric(18, 4)
_PLAIN_NUMBER_RE = re.compile(r"^[+-]?[\d.,]+$")
_THOUSANDS_GROUP_RE = re.compile(r"^\d{1,3}(?:,\d{3})+$")
_DOT_THOUSANDS_GROUP_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+$")
_INT_RE = re.compile(r"^[+-]?\d+$")


def _check_numeric_18_4_bounds(
    value: Decimal,
    raw_display: str,
    applied_rule: str,
) -> tuple[Decimal | None, NormalizationStatus, str | None, str | None, str | None]:
    if not value.is_finite():
        return None, "error", "MALFORMED_NUMBER", f"Non-finite number '{raw_display}'.", applied_rule

    exp = value.as_tuple().exponent
    if isinstance(exp, int) and -exp > 4:
        return (
            None,
            "error",
            "PRECISION_EXCEEDED",
            f"Value '{raw_display}' exceeds maximum 4 decimal places for Numeric(18,4).",
            applied_rule,
        )

    if abs(value) >= _MAX_INTEGER_BOUND:
        return (
            None,
            "error",
            "NUMERIC_OVERFLOW",
            f"Value '{raw_display}' exceeds maximum Numeric(18,4) integer precision.",
            applied_rule,
        )

    return value, "normalized", None, None, applied_rule


def normalize_decimal(
    raw: str | None,
    *,
    decimal_format: DecimalFormatHint = "auto",
) -> tuple[Decimal | None, NormalizationStatus, str | None, str | None, str | None]:
    """Normalize a raw numeric/monetary string into Decimal without silent rounding."""
    if raw is None or not raw.strip():
        return None, "empty", None, None, "empty_value"

    cleaned = raw.strip().replace(" ", "")
    is_negative_parens = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_negative_parens = True
        cleaned = cleaned[1:-1].strip()

    if not cleaned or not _PLAIN_NUMBER_RE.match(cleaned):
        return (
            None,
            "error",
            "MALFORMED_NUMBER",
            f"Value '{raw.strip()}' is not a valid numeric representation.",
            "malformed",
        )

    sign = "-" if is_negative_parens else ""
    if cleaned[0] in "+-":
        if is_negative_parens:
            return (
                None,
                "error",
                "MALFORMED_NUMBER",
                f"Conflicting signs in '{raw.strip()}'.",
                "malformed",
            )
        sign = "-" if cleaned[0] == "-" else ""
        unsigned = cleaned[1:]
    else:
        unsigned = cleaned

    if not unsigned or unsigned in (".", ","):
        return None, "error", "MALFORMED_NUMBER", f"Malformed number '{raw.strip()}'.", "malformed"

    has_dot = "." in unsigned
    has_comma = "," in unsigned
    applied_rule = "plain_decimal"
    canonical_str: str

    if not has_dot and not has_comma:
        canonical_str = f"{sign}{unsigned}"
        applied_rule = "accounting_parentheses" if is_negative_parens else "plain_integer"
    elif decimal_format == "dot_decimal":
        if has_comma:
            int_part = unsigned.split(".", 1)[0]
            if not _THOUSANDS_GROUP_RE.match(int_part):
                return (
                    None,
                    "error",
                    "MALFORMED_NUMBER",
                    f"Invalid thousands grouping in '{raw.strip()}' for dot-decimal format.",
                    "explicit_dot_decimal",
                )
        if unsigned.count(".") > 1:
            return None, "error", "MALFORMED_NUMBER", f"Multiple decimal points in '{raw.strip()}'.", "explicit_dot_decimal"
        canonical_str = f"{sign}{unsigned.replace(',', '')}"
        applied_rule = "explicit_dot_decimal"
    elif decimal_format == "comma_decimal":
        if has_dot:
            int_part = unsigned.split(",", 1)[0]
            if not _DOT_THOUSANDS_GROUP_RE.match(int_part):
                return (
                    None,
                    "error",
                    "MALFORMED_NUMBER",
                    f"Invalid thousands grouping in '{raw.strip()}' for comma-decimal format.",
                    "explicit_comma_decimal",
                )
        if unsigned.count(",") > 1:
            return None, "error", "MALFORMED_NUMBER", f"Multiple decimal commas in '{raw.strip()}'.", "explicit_comma_decimal"
        canonical_str = f"{sign}{unsigned.replace('.', '').replace(',', '.')}"
        applied_rule = "explicit_comma_decimal"
    else:
        # auto mode: never guess ambiguous single-separator 3-digit tails like 1,250 or 1.250
        if has_dot and has_comma:
            last_dot = unsigned.rfind(".")
            last_comma = unsigned.rfind(",")
            if last_dot > last_comma:
                int_part, frac_part = unsigned.split(".", 1)
                if "." in frac_part or not _THOUSANDS_GROUP_RE.match(int_part):
                    return (
                        None,
                        "ambiguous",
                        "AMBIGUOUS_NUMBER_FORMAT",
                        f"Ambiguous separators in '{raw.strip()}'.",
                        "ambiguous_separators",
                    )
                canonical_str = f"{sign}{int_part.replace(',', '')}.{frac_part}"
                applied_rule = "auto_dot_decimal"
            else:
                int_part, frac_part = unsigned.split(",", 1)
                if "," in frac_part or not _DOT_THOUSANDS_GROUP_RE.match(int_part):
                    return (
                        None,
                        "ambiguous",
                        "AMBIGUOUS_NUMBER_FORMAT",
                        f"Ambiguous separators in '{raw.strip()}'.",
                        "ambiguous_separators",
                    )
                canonical_str = f"{sign}{int_part.replace('.', '')}.{frac_part}"
                applied_rule = "auto_comma_decimal"
        elif has_comma:
            if unsigned.count(",") > 1:
                if not _THOUSANDS_GROUP_RE.match(unsigned):
                    return None, "error", "MALFORMED_NUMBER", f"Invalid comma grouping in '{raw.strip()}'.", "malformed"
                canonical_str = f"{sign}{unsigned.replace(',', '')}"
                applied_rule = "auto_thousands_comma"
            else:
                left, right = unsigned.split(",", 1)
                if len(right) == 3 and left.isdigit() and 1 <= len(left) <= 3:
                    return (
                        None,
                        "ambiguous",
                        "AMBIGUOUS_NUMBER_FORMAT",
                        f"Number '{raw.strip()}' is ambiguous (thousands vs 3-decimal comma); specify decimal format.",
                        "ambiguous_single_comma_3digits",
                    )
                canonical_str = f"{sign}{left}.{right}"
                applied_rule = "auto_decimal_comma"
        else:
            # only dot(s)
            if unsigned.count(".") > 1:
                if not _DOT_THOUSANDS_GROUP_RE.match(unsigned):
                    return None, "error", "MALFORMED_NUMBER", f"Invalid dot grouping in '{raw.strip()}'.", "malformed"
                canonical_str = f"{sign}{unsigned.replace('.', '')}"
                applied_rule = "auto_thousands_dot"
            else:
                left, right = unsigned.split(".", 1)
                if len(right) == 3 and left.isdigit() and 1 <= len(left) <= 3 and left != "0":
                    return (
                        None,
                        "ambiguous",
                        "AMBIGUOUS_NUMBER_FORMAT",
                        f"Number '{raw.strip()}' is ambiguous (thousands vs 3-decimal dot); specify decimal format.",
                        "ambiguous_single_dot_3digits",
                    )
                canonical_str = f"{sign}{unsigned}"
                applied_rule = "accounting_parentheses" if is_negative_parens else "auto_decimal_dot"

    try:
        dec = Decimal(canonical_str)
    except InvalidOperation:
        return None, "error", "MALFORMED_NUMBER", f"Could not parse '{raw.strip()}' as Decimal.", applied_rule

    return _check_numeric_18_4_bounds(dec, raw.strip(), applied_rule)


def normalize_integer(
    raw: str | None,
) -> tuple[int | None, NormalizationStatus, str | None, str | None, str | None]:
    """Normalize an integer identifier/sequence such as line_number."""
    if raw is None or not raw.strip():
        return None, "empty", None, None, "empty_value"

    cleaned = raw.strip()
    if not _INT_RE.match(cleaned):
        return (
            None,
            "error",
            "INVALID_INTEGER",
            f"Value '{cleaned}' is not a valid integer.",
            "integer",
        )
    return int(cleaned), "normalized", None, None, "integer"
