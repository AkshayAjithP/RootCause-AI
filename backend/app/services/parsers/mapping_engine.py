"""Deterministic column mapping suggestion engine (no LLM/AI)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from app.models.financial_enums import FinancialDocumentType
from app.services.parsers.canonical_fields import get_canonical_fields
from app.services.parsers.models import ParsedColumn

MatchMethod = Literal[
    "exact",
    "case_insensitive",
    "normalized_alias",
    "token_overlap",
    "ambiguous",
    "unmapped",
]

_TOKEN_RE = re.compile(r"[^a-z0-9]+")


def normalize_column_name(name: str) -> str:
    """Normalize a source or canonical column name for deterministic comparison."""
    return _TOKEN_RE.sub("_", name.strip().lower()).strip("_")


def _tokenize(name: str) -> set[str]:
    norm = normalize_column_name(name)
    return {tok for tok in norm.split("_") if tok}


@dataclass(frozen=True)
class ColumnMappingSuggestion:
    """Deterministic mapping suggestion for one source column."""

    source_column: str
    position: int
    suggested_canonical_field: str | None
    confidence: float
    match_method: MatchMethod
    requires_confirmation: bool
    candidate_fields: list[str] = field(default_factory=list)


def suggest_column_mappings(
    columns: list[ParsedColumn],
    *,
    document_type: FinancialDocumentType,
) -> list[ColumnMappingSuggestion]:
    """Deterministically suggest canonical fields without auto-assigning conflicts."""
    specs = get_canonical_fields(document_type)

    # Score every (column, canonical_field) pair
    scored_by_col: dict[str, list[tuple[float, MatchMethod, str]]] = {}
    for col in columns:
        if col.is_blank_header:
            scored_by_col[col.display_name] = []
            continue

        raw_trimmed = col.raw_name.strip()
        norm_col = normalize_column_name(raw_trimmed)
        col_tokens = _tokenize(raw_trimmed)
        matches: list[tuple[float, MatchMethod, str]] = []

        for spec in specs:
            if raw_trimmed == spec.name:
                matches.append((1.0, "exact", spec.name))
                continue
            if raw_trimmed.lower() == spec.name.lower():
                matches.append((0.95, "case_insensitive", spec.name))
                continue

            norm_aliases = {normalize_column_name(spec.name), *(normalize_column_name(a) for a in spec.aliases)}
            if norm_col and norm_col in norm_aliases:
                matches.append((0.85, "normalized_alias", spec.name))
                continue

            # Token overlap fallback (requires explicit user confirmation)
            if col_tokens:
                best_jaccard = 0.0
                for candidate_name in (spec.name, *spec.aliases):
                    cand_tokens = _tokenize(candidate_name)
                    if not cand_tokens:
                        continue
                    overlap = len(col_tokens & cand_tokens)
                    union = len(col_tokens | cand_tokens)
                    if union > 0 and overlap > 0:
                        best_jaccard = max(best_jaccard, overlap / union)
                if best_jaccard >= 0.5:
                    matches.append((round(0.55 + 0.15 * best_jaccard, 2), "token_overlap", spec.name))

        matches.sort(key=lambda item: (-item[0], item[2]))
        scored_by_col[col.display_name] = matches

    # Pick primary candidate per column, detecting ties/ambiguity
    provisional: dict[str, tuple[float, MatchMethod, str] | None] = {}
    ambiguous_cols: dict[str, list[str]] = {}

    for col in columns:
        matches = scored_by_col[col.display_name]
        if not matches:
            provisional[col.display_name] = None
            continue
        top_score, top_method, top_field = matches[0]
        tied = [m[2] for m in matches if abs(m[0] - top_score) < 0.01]
        if len(tied) > 1 or (top_method == "token_overlap" and len(matches) > 1 and matches[0][0] - matches[1][0] < 0.08):
            provisional[col.display_name] = None
            ambiguous_cols[col.display_name] = [m[2] for m in matches[:3]]
        else:
            provisional[col.display_name] = (top_score, top_method, top_field)

    # Prevent assigning multiple source columns to the same canonical field
    winners_by_canonical: dict[str, tuple[float, str]] = {}
    tied_canonical: set[str] = set()
    for col_name, match in provisional.items():
        if match is None:
            continue
        score, _, canonical = match
        prev = winners_by_canonical.get(canonical)
        if prev is None:
            winners_by_canonical[canonical] = (score, col_name)
        elif abs(score - prev[0]) < 0.01:
            tied_canonical.add(canonical)
        elif score > prev[0]:
            winners_by_canonical[canonical] = (score, col_name)

    results: list[ColumnMappingSuggestion] = []
    for col in columns:
        col_name = col.display_name
        if col_name in ambiguous_cols:
            results.append(
                ColumnMappingSuggestion(
                    source_column=col_name,
                    position=col.position,
                    suggested_canonical_field=None,
                    confidence=0.0,
                    match_method="ambiguous",
                    requires_confirmation=True,
                    candidate_fields=ambiguous_cols[col_name],
                )
            )
            continue

        match = provisional.get(col_name)
        if match is None:
            results.append(
                ColumnMappingSuggestion(
                    source_column=col_name,
                    position=col.position,
                    suggested_canonical_field=None,
                    confidence=0.0,
                    match_method="unmapped",
                    requires_confirmation=False,
                    candidate_fields=[],
                )
            )
            continue

        score, method, canonical = match
        if canonical in tied_canonical or winners_by_canonical.get(canonical, (0.0, ""))[1] != col_name:
            results.append(
                ColumnMappingSuggestion(
                    source_column=col_name,
                    position=col.position,
                    suggested_canonical_field=None,
                    confidence=score,
                    match_method="ambiguous",
                    requires_confirmation=True,
                    candidate_fields=[canonical],
                )
            )
            continue

        results.append(
            ColumnMappingSuggestion(
                source_column=col_name,
                position=col.position,
                suggested_canonical_field=canonical,
                confidence=score,
                match_method=method,
                requires_confirmation=(method == "token_overlap"),
                candidate_fields=[canonical],
            )
        )

    return results
