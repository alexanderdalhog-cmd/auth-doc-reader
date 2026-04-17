"""Masterfile reader/writer for the Tutor Me student tracking sheet.

The masterfile is a single-sheet xlsx with 38 columns. We update five
columns per auth per the training guide:
  - Authorization Comments   (append date-stamped entry)
  - 1st/2nd/3rd/4th Authorization  (fill next empty slot with date range)
  - Current Auth Expiration Date  (overwrite with new end date)
  - Hours Per Month  (append '<h> hours a month (<from> - <to>)')
  - Authorization Status  (set to 'Received')

Anything we can't confidently update goes to a 'Needs Review' sheet
so no row is silently mutated.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from .schema import ExtractedAuth, StudentMatch
from .validators import fmt_date, fmt_date_range, fmt_hours_entry, normalize_caseworker

# Canonical column headers we rely on. Keyed by our internal name.
COL = {
    "uci": "UCI",
    "student": "Student",
    "comments": "Authorization Comments",
    "auth_1": "Contract Service Date 1st Auth",
    "auth_2": "2nd Authorization",
    "auth_3": "3rd Authorization",
    "auth_4": "4th Authorization",
    "current_expiry": "Current Auth Expiration Date Format: MM/DD/YY",
    "hours": "Hours Per Month",
    "status": "Authorization Status",
}
AUTH_SLOT_KEYS = ["auth_1", "auth_2", "auth_3", "auth_4"]

NEEDS_REVIEW_SHEET = "Needs Review"
NEEDS_REVIEW_HEADERS = [
    "Timestamp",
    "PDF Filename",
    "Reason",
    "Extracted Student",
    "Extracted Client ID",
    "Auth Number",
    "Service Dates",
    "Hours/Month",
    "Confidence",
    "Warnings",
    "Match Score",
    "Match Reason",
]


@dataclass
class UpdateResult:
    row_index: int
    slot_used: str | None  # 'auth_1' ... 'auth_4', or None if overflow
    previous_hours: str
    previous_expiry: str
    backup_path: Path | None


def backup(masterfile_path: Path) -> Path:
    backup_dir = masterfile_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backup_dir / f"{masterfile_path.stem}.{ts}.xlsx"
    shutil.copy2(masterfile_path, dest)
    return dest


def _header_columns(ws: Worksheet) -> dict[str, int]:
    """Map header text -> 1-based column index."""
    headers: dict[str, int] = {}
    for col_idx, cell in enumerate(next(ws.iter_rows(min_row=1, max_row=1)), start=1):
        if cell.value:
            headers[str(cell.value).strip()] = col_idx
    return headers


def _resolve_column(headers: dict[str, int], wanted_header: str) -> int:
    """Allow small header variations — match first by exact, then by prefix."""
    if wanted_header in headers:
        return headers[wanted_header]
    for h, idx in headers.items():
        if h.strip().startswith(wanted_header.split(" Format")[0].strip()):
            return idx
    raise KeyError(f"Column not found in masterfile: {wanted_header!r}. "
                   f"Available: {list(headers)}")


def list_students(masterfile_path: Path) -> list[dict]:
    """Return [{'row_index', 'student', 'uci'}] for every non-empty data row."""
    wb = load_workbook(masterfile_path, read_only=False, data_only=True)
    ws = wb.active
    headers = _header_columns(ws)
    uci_col = _resolve_column(headers, COL["uci"])
    student_col = _resolve_column(headers, COL["student"])

    rows: list[dict] = []
    for row_idx in range(2, ws.max_row + 1):
        student = ws.cell(row=row_idx, column=student_col).value
        uci = ws.cell(row=row_idx, column=uci_col).value
        if not student and not uci:
            continue
        rows.append({
            "row_index": row_idx,
            "student": str(student).strip() if student else "",
            "uci": str(int(uci)) if isinstance(uci, float) and uci.is_integer()
                    else (str(uci).strip() if uci else None),
        })
    wb.close()
    return rows


def _find_next_empty_slot(ws: Worksheet, row_idx: int, headers: dict[str, int]) -> str | None:
    for key in AUTH_SLOT_KEYS:
        col = _resolve_column(headers, COL[key])
        if not ws.cell(row=row_idx, column=col).value:
            return key
    return None


def _append_comment(existing: str | None, entry: str) -> str:
    """Append a date-stamped entry on a new line at the bottom of the cell."""
    existing = (existing or "").rstrip()
    if existing:
        return f"{existing}\n\n{entry}"
    return entry


def _append_hours(existing: str | None, entry: str) -> str:
    existing = (existing or "").rstrip()
    if existing:
        return f"{existing}\n{entry}"
    return entry


def apply_update(
    masterfile_path: Path,
    row_index: int,
    auth: ExtractedAuth,
    received_date: date | None = None,
) -> UpdateResult:
    """Apply the 5-column update described in the training guide. Backs up first."""
    received_date = received_date or date.today()
    backup_path = backup(masterfile_path)

    wb = load_workbook(masterfile_path)
    ws = wb.active
    headers = _header_columns(ws)

    # Comments: append stamped entry
    comments_col = _resolve_column(headers, COL["comments"])
    prev_comments = ws.cell(row=row_index, column=comments_col).value
    stamp = fmt_date(received_date)
    caseworker_line = (
        f"Caseworker: {normalize_caseworker(auth.caseworker_name)}"
        if auth.caseworker_name else ""
    )
    entry_lines = [
        f"{stamp}: Authorization received.",
        f"AUTHORIZATION No. {auth.authorization_number}",
        f"{fmt_date_range(auth.service_start_date, auth.service_end_date)}"
        + (f" | {auth.hours_per_month:g} hours/month" if auth.hours_per_month else ""),
    ]
    if caseworker_line:
        entry_lines.append(caseworker_line)
    if auth.terms_notes:
        entry_lines.append(f"Terms: {auth.terms_notes}")
    if auth.warnings:
        entry_lines.append(f"[Extractor warnings: {'; '.join(auth.warnings)}]")
    entry = "\n".join(entry_lines)
    ws.cell(row=row_index, column=comments_col).value = _append_comment(prev_comments, entry)

    # Auth slot
    slot = _find_next_empty_slot(ws, row_index, headers)
    if slot:
        slot_col = _resolve_column(headers, COL[slot])
        ws.cell(row=row_index, column=slot_col).value = fmt_date_range(
            auth.service_start_date, auth.service_end_date
        )

    # Expiration
    expiry_col = _resolve_column(headers, COL["current_expiry"])
    prev_expiry = ws.cell(row=row_index, column=expiry_col).value
    ws.cell(row=row_index, column=expiry_col).value = fmt_date(auth.service_end_date)

    # Hours Per Month
    hours_col = _resolve_column(headers, COL["hours"])
    prev_hours = ws.cell(row=row_index, column=hours_col).value
    hours_entry = fmt_hours_entry(
        auth.hours_per_month, auth.service_start_date, auth.service_end_date
    )
    ws.cell(row=row_index, column=hours_col).value = _append_hours(prev_hours, hours_entry)

    # Status
    status_col = _resolve_column(headers, COL["status"])
    ws.cell(row=row_index, column=status_col).value = "Received"

    wb.save(masterfile_path)
    wb.close()

    return UpdateResult(
        row_index=row_index,
        slot_used=slot,
        previous_hours=str(prev_hours or ""),
        previous_expiry=str(prev_expiry or ""),
        backup_path=backup_path,
    )


def add_needs_review(
    masterfile_path: Path,
    pdf_path: Path,
    auth: ExtractedAuth | None,
    reason: str,
    match_result: StudentMatch | None = None,
) -> None:
    """Append a row to the 'Needs Review' sheet, creating it if missing."""
    wb = load_workbook(masterfile_path)
    if NEEDS_REVIEW_SHEET in wb.sheetnames:
        ws = wb[NEEDS_REVIEW_SHEET]
    else:
        ws = wb.create_sheet(NEEDS_REVIEW_SHEET)
        ws.append(NEEDS_REVIEW_HEADERS)

    ws.append([
        datetime.now().isoformat(timespec="seconds"),
        pdf_path.name,
        reason,
        auth.client_name if auth else "",
        auth.client_id if auth else "",
        auth.authorization_number if auth else "",
        fmt_date_range(auth.service_start_date, auth.service_end_date) if auth else "",
        f"{auth.hours_per_month:g}" if auth and auth.hours_per_month else "",
        auth.confidence if auth else "",
        "; ".join(auth.warnings) if auth and auth.warnings else "",
        f"{match_result.score:.1f}" if match_result else "",
        match_result.reason if match_result else "",
    ])
    wb.save(masterfile_path)
    wb.close()
