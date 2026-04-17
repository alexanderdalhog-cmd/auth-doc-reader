"""Pydantic models for authorization extraction and matching."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class ExtractedAuth(BaseModel):
    """Fields Claude extracts from a single auth PDF.

    Mirrors the masterfile update targets from the Auth Data Entry Training Guide:
    student identity (for row matching), service dates (for Authorization columns),
    hours (for Hours Per Month), and free-form context (for Authorization Comments).
    """

    authorization_number: str = Field(description="The unique auth/POS number, e.g. '99887766'.")
    authorization_date: date | None = Field(
        default=None, description="The document date on the PDF header."
    )

    client_name: str = Field(description="Student/client full name, as written on the PDF.")
    client_id: str | None = Field(
        default=None, description="Client/student ID or UCI for disambiguation."
    )
    client_dob: date | None = Field(default=None, description="Date of birth if present.")

    caseworker_name: str | None = Field(
        default=None,
        description="Caseworker / case manager / service coordinator name. Normalize "
        "'LAST, FIRST' into 'First Last'.",
    )

    service_description: str = Field(
        description="Service type, e.g. 'Academic Coaching', 'Tutoring'."
    )
    hours_per_month: float | None = Field(
        default=None,
        description="Authorized hours per month. Capture the period separately in "
        "hours_period_notes if the doc expresses a different cadence.",
    )
    hours_period_notes: str | None = Field(
        default=None,
        description="Free-text note if the hours aren't a clean monthly figure "
        "(e.g. 'weekly', 'total across period').",
    )

    service_start_date: date = Field(description="Authorized service start date.")
    service_end_date: date = Field(description="Authorized service end date.")

    max_months: int | None = Field(default=None, description="Max months covered, if stated.")
    max_total_amount: float | None = Field(
        default=None, description="Max authorized dollar amount, if stated."
    )

    vendor_name: str | None = Field(default=None)
    terms_notes: str | None = Field(
        default=None,
        description="Free-text 'Authorization Term' / 'Comments' content useful as audit trail.",
    )

    confidence: Literal["high", "medium", "low"] = Field(
        description="Self-reported confidence in the extraction. Drop to 'low' if "
        "any critical field (student name, auth #, service dates) was ambiguous."
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Human-readable notes about ambiguities, missing fields, or "
        "assumptions made during extraction.",
    )


class StudentMatch(BaseModel):
    """Result of matching an ExtractedAuth to a masterfile row."""

    row_index: int | None  # 1-based row in the masterfile (None if no match)
    student_name: str | None
    uci: str | None
    score: float  # 0-100 fuzzy score
    reason: str  # why this was chosen / why no match

    @property
    def is_match(self) -> bool:
        return self.row_index is not None
