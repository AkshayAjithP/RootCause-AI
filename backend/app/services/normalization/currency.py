"""Deterministic currency normalization with explicit ambiguity rejection."""

from __future__ import annotations

from app.services.normalization.models import NormalizationStatus

SUPPORTED_ISO_CURRENCIES = frozenset(
    {
        "AED",
        "AUD",
        "BRL",
        "CAD",
        "CHF",
        "CNY",
        "DKK",
        "EUR",
        "GBP",
        "HKD",
        "IDR",
        "INR",
        "JPY",
        "KRW",
        "MXN",
        "MYR",
        "NOK",
        "NZD",
        "PHP",
        "PLN",
        "SAR",
        "SEK",
        "SGD",
        "THB",
        "TRY",
        "USD",
        "ZAR",
    }
)

CURRENCY_ALIASES: dict[str, str] = {
    "US$": "USD",
    "US DOLLAR": "USD",
    "US DOLLARS": "USD",
    "U.S. DOLLAR": "USD",
    "₹": "INR",
    "RS": "INR",
    "RS.": "INR",
    "INR RUPEES": "INR",
    "INDIAN RUPEE": "INR",
    "€": "EUR",
    "EURO": "EUR",
    "EUROS": "EUR",
    "£": "GBP",
    "POUND STERLING": "GBP",
    "CA$": "CAD",
    "C$": "CAD",
    "A$": "AUD",
    "AU$": "AUD",
    "S$": "SGD",
    "¥": "JPY",
    "JP¥": "JPY",
}

_AMBIGUOUS_SYMBOLS = frozenset({"$"})


def normalize_currency(
    raw: str | None,
) -> tuple[str | None, NormalizationStatus, str | None, str | None, str | None]:
    """Normalize supported currency codes/aliases without guessing bare '$'."""
    if raw is None or not raw.strip():
        return None, "empty", None, None, "empty_value"

    cleaned = " ".join(raw.strip().upper().split())

    if cleaned in _AMBIGUOUS_SYMBOLS:
        return (
            None,
            "ambiguous",
            "AMBIGUOUS_CURRENCY_SYMBOL",
            f"Currency symbol '{raw.strip()}' is ambiguous (USD/CAD/AUD/SGD); provide an explicit ISO currency code.",
            "ambiguous_symbol",
        )

    if cleaned in SUPPORTED_ISO_CURRENCIES:
        return cleaned, "normalized", None, None, "iso_code"

    alias_target = CURRENCY_ALIASES.get(cleaned)
    if alias_target is not None:
        return alias_target, "normalized", None, None, "currency_alias"

    return (
        None,
        "error",
        "UNSUPPORTED_CURRENCY",
        f"Unsupported or unrecognized currency '{raw.strip()}'.",
        "unsupported_currency",
    )
