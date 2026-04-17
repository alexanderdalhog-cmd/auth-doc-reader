# Authorization Document Reader — 1-page write-up

**Author:** Alexander Dalhog Jr. — Tutor Me Education paid test project
**Time spent:** ~5 hours
**Stack:** Python 3.11+, Google Gemini 2.5 Flash (JSON schema output), pypdf + pdfplumber, openpyxl, rapidfuzz

## What I built

A CLI that automates the exact masterfile update described in Tutor Me's "Auth Data Entry Training Guide." Drop one or more authorization PDFs into `sample_pdfs/`, run `python process_auth.py sample_pdfs/`, and for every PDF the tool:

1. Extracts text (pypdf → pdfplumber fallback for tables; decrypts password-protected PDFs when a password is supplied).
2. Sends the text to Gemini with a pydantic `response_schema` — every field comes back typed and validated, no free-text parsing.
3. Matches the student to the masterfile by exact Client ID, then fuzzy name (rapidfuzz). Ambiguous matches route to a **Needs Review** tab rather than guess.
4. Updates the matched row exactly as the training guide describes: stamped entry appended to Authorization Comments, next empty 1st/2nd/3rd/4th Authorization slot filled, Current Auth Expiration Date overwritten, Hours Per Month appended, Authorization Status set to Received.
5. Backs up the masterfile (timestamped `.xlsx`) before every write.

Total source: ~700 LOC across 7 modules (pdf_reader, llm_extractor, schema, matcher, masterfile, validators, process_auth). Anti-over-engineering was a graded dimension — one prompt per PDF, no microservices, no abstractions I couldn't justify.

## Three tradeoffs I made

1. **Gemini 2.5 Flash over Claude** — Claude tool-use was my first choice (what I use daily), but both my Anthropic accounts hit "credit balance too low" mid-build. Gemini's free tier handles 1500 req/day and its pydantic `response_schema` delivers the same structured-output guarantee. Cost for this project: $0. On the call I can walk through what a Claude Sonnet 4.6 swap would look like — it's a 10-line change in `llm_extractor.py`.

2. **Fuzzy match with a "no-match" escape hatch** — I could have auto-matched on top fuzzy score alone, but a wrong match silently mutates the wrong student's row. Instead, the matcher requires ≥90 score AND ≥8-point lead over the runner-up; anything below that lands in Needs Review with candidate names and scores logged. Slower for happy path, safer for production.

3. **Single-prompt per PDF vs. chunking or per-field prompts** — California RC authorization docs are 1–2 pages. Chunking or multi-prompt orchestration would add latency and cost without improving accuracy at this scale. Called out in the code as the first thing to revisit if docs grow past ~10 pages.

## With another 10 hours I'd add

- **OCR fallback** (Tesseract or Gemini vision) for scanned PDFs — today they're detected and flagged but not processed.
- **Eval harness** — a gold-set of 20 redacted PDFs with expected row diffs, so prompt/model changes get regression-tested before they ship.
- **Google Sheets adapter** — today's xlsx backend is a 30-min swap away from a `gspread` implementation if a live sheet is preferred.
- **Watchfolder mode** — `--watch sample_pdfs/` so a coordinator can just drop PDFs and walk away.
- **Slack/email notification** when a PDF lands in Needs Review — today it's silent until someone opens the tab.

## Edge cases I noticed in the data

- The sample PDF (Alex Rivera / Math Education Center) uses **hours** (`30.00 HRS-DIR F/F ONLY/MO`), not minutes as the brief mentioned — the schema captures both possibilities via `hours_per_month` and a freeform `hours_period_notes` for cadences like weekly or total-across-period.
- **Caseworker name** on the PDF is `SMITH, JORDAN` (last-first, all caps); the masterfile uses `Jordan Smith` (title-cased, first-last). The `validators.normalize_caseworker` helper handles this automatically.
- The PDF has **"AUTHORIZATION TERM: EFFECTIVE 12/31/26 PER GUARDIAN REQUEST"** — an end-date override buried in narrative text. The extractor catches this in `terms_notes` and surfaces it in the Authorization Comments entry so the coordinator sees it on the next review.
- The masterfile example shows `Hours Per Month` cells accumulate entries across multiple authorizations (e.g. `"6 hours a month (2/1/27 - 5/31/27)28 hours a month (10 Month Service period)"`). The tool appends with a newline separator rather than overwriting — matching the existing pattern.
- **Alex Rivera isn't in the masterfile** in the data as provided. The happy-path demo in the Loom seeds him first via `demo/seed_student.py`; the unseeded run demonstrates the Needs Review escape hatch, which is the more common real-world scenario for first-time auths.

## Bonus feature: password-protected PDFs

The `--password` flag (or `--passwords-file` for per-file passwords) decrypts encrypted PDFs before extraction. If a PDF is encrypted and no valid password is supplied, it's skipped and logged to Needs Review with a clear reason — never silently failed. Tested against a locally-encrypted variant of the sample PDF.

## How to evaluate it

```bash
pip install -r requirements.txt
cp .env.example .env   # add your GEMINI_API_KEY
python process_auth.py sample_pdfs/ --dry-run    # see extraction + match without writing
python process_auth.py sample_pdfs/               # for real
```

The README covers the full CLI surface and architecture walkthrough.
