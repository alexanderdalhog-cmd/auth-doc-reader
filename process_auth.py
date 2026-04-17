#!/usr/bin/env python3
"""Authorization Document Reader — CLI entry point.

Reads one or more Authorization PDFs, extracts structured fields via Claude,
matches each to a student in the masterfile, and updates the row per the
training guide. Anything ambiguous routes to a 'Needs Review' sheet.

Usage:
    python process_auth.py sample_pdfs/
    python process_auth.py sample_pdfs/auth_alex_rivera.pdf
    python process_auth.py sample_pdfs/ --masterfile path/to/masterfile.xlsx
    python process_auth.py sample_pdfs/ --dry-run

Exit codes:
    0 = all PDFs processed (incl. ones routed to Needs Review, which is not a failure)
    1 = fatal error (missing masterfile, missing API key, etc.)
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from src import llm_extractor, masterfile, matcher, pdf_reader
from src.schema import ExtractedAuth

DEFAULT_MASTERFILE = Path(__file__).parent / "masterfile" / "masterfile.xlsx"


def _collect_pdfs(input_path: Path) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    if input_path.is_dir():
        return sorted(p for p in input_path.glob("*.pdf"))
    raise SystemExit(f"Input path not found: {input_path}")


def _print_header():
    print("=" * 72)
    print("  Tutor Me — Authorization Document Reader")
    print("=" * 72)


def _print_summary(results: list[dict]) -> None:
    print()
    print("-" * 72)
    print(f"  Summary ({len(results)} PDF{'s' if len(results) != 1 else ''})")
    print("-" * 72)
    for r in results:
        status = r["status"]
        marker = {"updated": "OK ", "review": "!! ", "skipped": "-- "}.get(status, "?? ")
        print(f"  {marker} {r['pdf']:<40} {status:<8} {r['detail']}")
    print()


def _print_extraction(auth: ExtractedAuth) -> None:
    print(f"    student         : {auth.client_name}  (id={auth.client_id or '-'})")
    print(f"    authorization # : {auth.authorization_number}")
    print(f"    service         : {auth.service_description}")
    print(f"    hours/month     : {auth.hours_per_month}")
    print(f"    service dates   : {auth.service_start_date} -> {auth.service_end_date}")
    print(f"    caseworker      : {auth.caseworker_name or '(none)'}")
    print(f"    confidence      : {auth.confidence}")
    if auth.warnings:
        print(f"    warnings        : {'; '.join(auth.warnings)}")


def process_one(
    pdf_path: Path,
    masterfile_path: Path,
    dry_run: bool,
    password: str | None = None,
) -> dict:
    print(f"\n[+] {pdf_path.name}")

    pdf_text = pdf_reader.extract_text(pdf_path, password=password)
    if pdf_text.decrypt_failed:
        print("    skipped: encrypted PDF and no valid password provided")
        if not dry_run:
            masterfile.add_needs_review(
                masterfile_path, pdf_path, None,
                reason="Encrypted PDF: no password or wrong password",
            )
        return {"pdf": pdf_path.name, "status": "skipped",
                "detail": "encrypted (no/wrong password)"}
    if pdf_text.is_encrypted:
        print("    note: PDF was encrypted, decrypted successfully with provided password")
    if pdf_text.is_scanned:
        print("    skipped: no text layer (looks like a scan)")
        if not dry_run:
            masterfile.add_needs_review(
                masterfile_path, pdf_path, None,
                reason="PDF has no text layer (likely a scan)",
            )
        return {"pdf": pdf_path.name, "status": "skipped", "detail": "scanned PDF"}

    auth = llm_extractor.extract(pdf_text.text)
    _print_extraction(auth)

    students = masterfile.list_students(masterfile_path)
    result = matcher.match(auth.client_name, auth.client_id, students)
    print(f"    match           : {result.reason} (score {result.score:.1f})")

    if not result.is_match:
        if not dry_run:
            masterfile.add_needs_review(
                masterfile_path, pdf_path, auth,
                reason=f"Student match failed: {result.reason}",
                match_result=result,
            )
        return {
            "pdf": pdf_path.name,
            "status": "review",
            "detail": f"no match (best score {result.score:.1f})",
        }

    if auth.confidence == "low":
        if not dry_run:
            masterfile.add_needs_review(
                masterfile_path, pdf_path, auth,
                reason="Extractor reported low confidence",
                match_result=result,
            )
        return {
            "pdf": pdf_path.name,
            "status": "review",
            "detail": "low extraction confidence",
        }

    if dry_run:
        print(f"    [dry-run] would update row {result.row_index}")
        return {"pdf": pdf_path.name, "status": "updated", "detail": f"row {result.row_index} (dry-run)"}

    update = masterfile.apply_update(masterfile_path, result.row_index, auth, received_date=date.today())
    if update.slot_used is None:
        print("    note: all 4 Authorization slots were full; logging to Needs Review")
        masterfile.add_needs_review(
            masterfile_path, pdf_path, auth,
            reason="All 4 Authorization slots full (slot overflow)",
            match_result=result,
        )
        return {
            "pdf": pdf_path.name,
            "status": "review",
            "detail": f"row {result.row_index} updated but slot overflow",
        }

    print(f"    updated row {result.row_index}, slot '{update.slot_used}', backup -> {update.backup_path.name}")
    return {
        "pdf": pdf_path.name,
        "status": "updated",
        "detail": f"row {result.row_index}, slot={update.slot_used}",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Process Authorization PDFs into the Tutor Me masterfile.")
    ap.add_argument("input", type=Path, help="PDF file or folder of PDFs")
    ap.add_argument("--masterfile", type=Path, default=DEFAULT_MASTERFILE,
                    help=f"Path to masterfile.xlsx (default: {DEFAULT_MASTERFILE})")
    ap.add_argument("--dry-run", action="store_true",
                    help="Extract and match only; don't write to masterfile.")
    ap.add_argument("--password", type=str, default=None,
                    help="Password to decrypt any encrypted PDFs (applies to all inputs).")
    ap.add_argument("--passwords-file", type=Path, default=None,
                    help="JSON file mapping PDF filename -> password, for per-file passwords.")
    args = ap.parse_args()

    load_dotenv(override=True)

    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        print("ERROR: GEMINI_API_KEY not set (put it in .env or export it).", file=sys.stderr)
        return 1
    if not args.masterfile.exists():
        print(f"ERROR: masterfile not found at {args.masterfile}", file=sys.stderr)
        return 1

    _print_header()
    print(f"  masterfile : {args.masterfile}")
    print(f"  input      : {args.input}")
    print(f"  dry-run    : {args.dry_run}")

    pdfs = _collect_pdfs(args.input)
    if not pdfs:
        print("No PDFs found.")
        return 0

    passwords_map = pdf_reader.load_password_map(args.passwords_file)
    results: list[dict] = []
    for p in pdfs:
        pw = passwords_map.get(p.name, args.password)
        results.append(process_one(p, args.masterfile, args.dry_run, password=pw))
    _print_summary(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
