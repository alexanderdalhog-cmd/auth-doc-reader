# Authorization Document Reader

A CLI that reads "Authorization to Provide Services" PDFs, extracts the fields via Claude, and updates the Tutor Me student masterfile — the same manual process described in the Auth Data Entry Training Guide, automated.

## What it does (per PDF)

1. Extracts text from the PDF (`pypdf`, with `pdfplumber` fallback for tables).
2. Sends text to Claude using tool-use to get structured fields (student, auth #, service dates, hours, caseworker, etc.).
3. Finds the matching student in the masterfile by Client ID first, then fuzzy-matches on name.
4. Updates the row per the training guide:
   - Appends a date-stamped entry to **Authorization Comments**
   - Fills the next empty slot among **1st/2nd/3rd/4th Authorization**
   - Overwrites **Current Auth Expiration Date** with the new end date
   - Appends the new `N hours a month (from - to)` line to **Hours Per Month**
   - Sets **Authorization Status** to `Received`
5. Backs up the masterfile before every write (timestamped `.xlsx` under `masterfile/backups/`).

Anything ambiguous (no match, low extraction confidence, scanned PDF, all 4 auth slots full) is routed to a **Needs Review** sheet appended to the workbook — nothing is silently mutated.

## Setup

Requires **Python 3.11+**.

```bash
cd auth-doc-reader
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# edit .env and set GEMINI_API_KEY (grab one free at https://aistudio.google.com/apikey)
```

## Run

```bash
# process every PDF in sample_pdfs/
python process_auth.py sample_pdfs/

# process one file
python process_auth.py sample_pdfs/auth_alex_rivera.pdf

# extract and match only, no writes (safe for first-run review)
python process_auth.py sample_pdfs/ --dry-run

# point at a different masterfile
python process_auth.py sample_pdfs/ --masterfile path/to/other.xlsx

# password-protected PDFs — apply one password to every input:
python process_auth.py sample_pdfs/ --password tutorme123

# or use per-file passwords (JSON map of filename -> password):
# passwords.json:   {"auth_locked.pdf": "secret"}
python process_auth.py sample_pdfs/ --passwords-file passwords.json
```

Output per PDF includes the extracted fields, the matched row, and the backup path.

## Architecture

```
process_auth.py           CLI — iterate PDFs, orchestrate the pipeline
src/
  pdf_reader.py           pypdf + pdfplumber text extraction, disk cache, scan detection
  llm_extractor.py        Claude tool-use call, validated against pydantic schema
  schema.py               ExtractedAuth + StudentMatch pydantic models
  matcher.py              Client ID exact match, then rapidfuzz WRatio w/ confidence threshold
  masterfile.py           openpyxl read/write, backup, Needs Review sheet
  validators.py           date + hours formatting to match masterfile style
```

**Single-prompt-per-PDF** — auth docs are 1–4 pages; chunking would be over-engineering. Model is `gemini-2.5-flash` by default (free tier). Swap with env var `GEMINI_MODEL` if you want to try `gemini-2.5-pro`.

**Conservative matcher** — exact Client ID wins. Otherwise fuzzy name match must score ≥90 AND beat the runner-up by ≥8 points. Anything between 75 and 90 is routed to Needs Review with candidates listed, not auto-matched.

## What's handled

- Format diversity — Claude adapts prompt-to-prompt; no regex tied to one district's layout.
- Missing fields — extractor returns `null` and lists a warning; nothing crashes.
- Wrong/typo student names — fuzzy match surfaces with score; ambiguous ones go to Needs Review.
- All 4 Authorization columns full — flagged to Needs Review with `slot_overflow` reason.
- Scanned PDFs (no text layer) — detected and flagged; OCR fallback is documented as the next step.
- `"LAST, FIRST"` caseworker names — normalized to `"First Last"` before writing.
- **Password-protected PDFs** — decrypts with a supplied password (single `--password` or a `--passwords-file` JSON map). Encrypted PDFs without a valid password route to Needs Review with an explicit reason.

## What's not handled (called out in the write-up)

- OCR on scanned PDFs (Tesseract or Claude vision would slot into `pdf_reader.py`).
- Google Sheets adapter (the xlsx path is the only backend right now).
- Eval harness with a gold-set of PDFs (a day of work; single biggest ROI for correctness).
- Slack / email notifications when a row lands in Needs Review.
