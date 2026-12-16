"""Deterministic header-row detection with confidence scoring."""

from __future__ import annotations

import re

from app.models.financial_enums import FinancialDocumentType
from app.services.parsers.canonical_fields import get_canonical_fields
from app.services.parsers.models import HeaderConfidence, HeaderDetectionResult

_NUMERIC_OR_DATE_RE = re.compile(
    r"^[\s$€£₹+\-(),.0-9/:\-]+$"
)
_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")


def _normalize_label(value: str) -> str:
    return _NORMALIZE_RE.sub("_", value.strip().lower()).strip("_")


def _looks_like_text_header(cell: str | None) -> bool:
    if cell is None:
        return False
    stripped = cell.strip()
    if not stripped or len(stripped) > 80:
        return False
    if _NUMERIC_OR_DATE_RE.match(stripped):
        return False
    return any(ch.isalpha() for ch in stripped)


def detect_header_row(
    candidate_rows: list[tuple[int, list[str | None]]],
    *,
    document_type: FinancialDocumentType | None = None,
) -> HeaderDetectionResult:
    """Select the most likely header row from non-empty candidate rows."""
    if not candidate_rows:
        return HeaderDetectionResult(
            selected_row_number=None,
            confidence="none",
            reason="No non-empty rows found for header detection.",
            candidate_rows=[],
        )

    known_tokens: set[str] = set()
    if document_type is not None:
        for spec in get_canonical_fields(document_type):
            known_tokens.add(_normalize_label(spec.name))
            for alias in spec.aliases:
                known_tokens.add(_normalize_label(alias))

    # Precompute typical data width from rows in the sample
    widths = [len(row) for _, row in candidate_rows]
    max_width = max(widths) if widths else 0

    scored: list[tuple[float, int, int, int]] = []
    for idx, (row_num, row) in enumerate(candidate_rows):
        non_empty = [c.strip() for c in row if c is not None and c.strip()]
        if not non_empty:
            continue

        text_cells = [c for c in non_empty if _looks_like_text_header(c)]
        text_ratio = len(text_cells) / len(non_empty)
        unique_ratio = len({c.lower() for c in non_empty}) / len(non_empty)

        alias_hits = sum(
            1 for c in non_empty if _normalize_label(c) in known_tokens
        )

        # Check width consistency with the following rows (real headers match data width)
        following = [len(r) for _, r in candidate_rows[idx + 1 : idx + 6]]
        width_match = 0.0
        if following:
            avg_follow = sum(following) / len(following)
            if avg_follow > 0:
                width_match = 1.0 - min(abs(len(row) - avg_follow) / max(len(row), avg_follow), 1.0)
        elif max_width > 0:
            width_match = len(row) / max_width

        # Penalize single-cell title banners above multi-column tables
        single_cell_penalty = -3.0 if (len(non_empty) == 1 and max_width >= 3) else 0.0

        score = (
            text_ratio * 3.0
            + unique_ratio * 2.0
            + min(alias_hits, 5) * 1.5
            + width_match * 2.0
            + (0.5 if idx == 0 else 0.0)
            + single_cell_penalty
        )
        scored.append((score, alias_hits, len(non_empty), row_num))

    if not scored:
        return HeaderDetectionResult(
            selected_row_number=None,
            confidence="none",
            reason="No candidate header rows contained readable labels.",
            candidate_rows=[],
        )

    scored.sort(key=lambda item: (-item[0], item[3]))
    top_score, top_aliases, top_non_empty, best_row = scored[0]
    runner_score = scored[1][0] if len(scored) > 1 else -999.0
    margin = top_score - runner_score

    top_row_values = next(r for rn, r in candidate_rows if rn == best_row)
    non_empty_top = [c for c in top_row_values if c is not None and c.strip()]
    top_text_ratio = (
        sum(1 for c in non_empty_top if _looks_like_text_header(c)) / len(non_empty_top)
        if non_empty_top
        else 0.0
    )

    confidence: HeaderConfidence
    if top_text_ratio >= 0.7 and (top_aliases >= 2 or (margin >= 1.2 and top_non_empty >= 2)):
        confidence = "high"
        reason = f"Row {best_row} has strong header structure ({top_aliases} domain field matches)."
    elif top_text_ratio >= 0.5 and top_non_empty >= 2:
        confidence = "medium"
        reason = f"Row {best_row} appears to be the header row; please verify before confirming."
    else:
        confidence = "low"
        reason = f"Row {best_row} has low header confidence (numeric/ambiguous labels); manual verification recommended."

    return HeaderDetectionResult(
        selected_row_number=best_row,
        confidence=confidence,
        reason=reason,
        candidate_rows=[item[3] for item in scored[:5]],
    )
