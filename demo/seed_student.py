"""Demo helper: add a new intake stub to the masterfile.

Used for the Loom walkthrough to show the two-scene story:
  Scene 1: run tool -> student not in sheet -> Needs Review
  Scene 2: coordinator adds the student (this script) -> rerun -> full update

Usage:
    python demo/seed_student.py <uci> "<Full Name>" ["<Guardian Name>"]
"""
import sys
from pathlib import Path

from openpyxl import load_workbook

MASTERFILE = Path(__file__).parent.parent / "masterfile" / "masterfile.xlsx"


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    uci = sys.argv[1]
    name = sys.argv[2]
    guardian = sys.argv[3] if len(sys.argv) > 3 else ""

    wb = load_workbook(MASTERFILE)
    ws = wb["Sheet1"]
    headers = {c.value: i for i, c in enumerate(ws[1], start=1) if c.value}

    # find first empty row
    row = ws.max_row + 1
    for r in range(2, ws.max_row + 1):
        if not ws.cell(row=r, column=headers["Student"]).value:
            row = r
            break

    ws.cell(row=row, column=headers["UCI"]).value = uci
    ws.cell(row=row, column=headers["Student"]).value = name
    if guardian and "Guardian Name" in headers:
        ws.cell(row=row, column=headers["Guardian Name"]).value = guardian
    if "CL Director" in headers:
        ws.cell(row=row, column=headers["CL Director"]).value = "Other"

    wb.save(MASTERFILE)
    print(f"Seeded row {row}: UCI={uci}, Student={name}"
          + (f", Guardian={guardian}" if guardian else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
