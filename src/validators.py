"""Post-LLM normalization of dates and hours into masterfile format.

The masterfile uses MM/DD/YY for date columns (per the column header
'Current Auth Expiration Date Format: MM/DD/YY'). Cell strings use
'M/D/YY - M/D/YY' ranges for the Authorization slots. We enforce both.
"""
from __future__ import annotations

from datetime import date


def fmt_date(d: date | None) -> str:
    """Render a date as M/D/YY (no zero-padding), matching the masterfile style."""
    if d is None:
        return ""
    return f"{d.month}/{d.day}/{str(d.year)[-2:]}"


def fmt_date_range(start: date, end: date) -> str:
    return f"{fmt_date(start)} - {fmt_date(end)}"


def fmt_hours_entry(hours: float | None, start: date, end: date) -> str:
    """Matches existing masterfile entries: '6 hours a month (2/1/27 - 5/31/27)'."""
    if hours is None:
        return f"(unknown hours) ({fmt_date_range(start, end)})"
    display = int(hours) if hours == int(hours) else hours
    return f"{display} hours a month ({fmt_date_range(start, end)})"


def normalize_caseworker(raw: str | None) -> str | None:
    """'SMITH, JORDAN' -> 'Jordan Smith'. Pass through if already normal."""
    if not raw:
        return None
    raw = raw.strip()
    if "," in raw:
        last, first = (p.strip() for p in raw.split(",", 1))
        return f"{first.title()} {last.title()}"
    return raw.title()
