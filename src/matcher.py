"""Fuzzy match an extracted auth to a masterfile row.

Strategy:
1. If the extracted client_id exactly equals a row's UCI, that's the match.
2. Otherwise, fuzzy-match on student name (rapidfuzz.WRatio).
3. If top score >= STRONG_MATCH_THRESHOLD and the second-best is far behind,
   confirm the match.
4. If top score is between WEAK_MATCH_THRESHOLD and STRONG, surface the
   candidates via StudentMatch.reason — the masterfile writer will route
   these to the Needs Review tab rather than guess.
5. Below WEAK, no match.

This is conservative on purpose: a wrong match silently mutates the wrong
student's row. A "needs review" hit just makes a human look.
"""
from __future__ import annotations

from rapidfuzz import fuzz, process

from .schema import StudentMatch

STRONG_MATCH_THRESHOLD = 90.0
WEAK_MATCH_THRESHOLD = 75.0
MARGIN_REQUIRED = 8.0  # best must beat second-best by at least this much


def match(
    extracted_name: str,
    extracted_id: str | None,
    masterfile_rows: list[dict],
) -> StudentMatch:
    """
    masterfile_rows: list of {'row_index': int, 'student': str, 'uci': str|None}
    """
    # 1. Exact UCI/ID hit is authoritative
    if extracted_id:
        for row in masterfile_rows:
            if row["uci"] and str(row["uci"]).strip() == str(extracted_id).strip():
                return StudentMatch(
                    row_index=row["row_index"],
                    student_name=row["student"],
                    uci=row["uci"],
                    score=100.0,
                    reason="exact UCI/Client ID match",
                )

    # 2. Fuzzy name match
    names = [r["student"] or "" for r in masterfile_rows]
    if not names or not extracted_name:
        return StudentMatch(
            row_index=None, student_name=None, uci=None, score=0.0,
            reason="no candidates in masterfile" if not names else "no extracted name",
        )

    results = process.extract(
        extracted_name, names, scorer=fuzz.WRatio, limit=3
    )
    if not results:
        return StudentMatch(
            row_index=None, student_name=None, uci=None, score=0.0,
            reason="rapidfuzz returned no candidates",
        )

    top_name, top_score, top_idx = results[0]
    second_score = results[1][1] if len(results) > 1 else 0.0
    matched_row = masterfile_rows[top_idx]

    if top_score >= STRONG_MATCH_THRESHOLD and (top_score - second_score) >= MARGIN_REQUIRED:
        return StudentMatch(
            row_index=matched_row["row_index"],
            student_name=matched_row["student"],
            uci=matched_row["uci"],
            score=top_score,
            reason=f"strong fuzzy name match (second-best '{results[1][0]}' at {second_score:.1f})"
            if len(results) > 1 else f"strong fuzzy name match (score {top_score:.1f})",
        )

    if top_score >= WEAK_MATCH_THRESHOLD:
        candidates = ", ".join(f"{n} ({s:.0f})" for n, s, _ in results)
        return StudentMatch(
            row_index=None,  # deliberately no match -> routes to Needs Review
            student_name=None,
            uci=None,
            score=top_score,
            reason=f"ambiguous: top match too close to runners-up. Candidates: {candidates}",
        )

    return StudentMatch(
        row_index=None,
        student_name=None,
        uci=None,
        score=top_score,
        reason=f"no candidate above {WEAK_MATCH_THRESHOLD:.0f} threshold (best: '{top_name}' at {top_score:.1f})",
    )
