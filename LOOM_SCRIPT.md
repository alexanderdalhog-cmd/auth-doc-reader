# Loom Walkthrough Script (5 minutes, unrehearsed)

Read this once, then hit record and talk naturally. Skip any scene that feels redundant — 5 min is the cap.

## Setup (do before recording)

1. Make sure `.env` has your `GEMINI_API_KEY` set
2. Restore the original masterfile:
   ```bash
   cp "/c/Users/MYPC/Downloads/Final Test - Ai Automation Auth Workflow-20260417T201631Z-3-001/Final Test - Ai Automation Auth Workflow/AI automation example sheet 1.xlsx" masterfile/masterfile.xlsx
   rm -f masterfile/backups/*.xlsx .cache/llm/*.json
   ```
3. Open two windows side by side: VS Code (with the project) and a terminal
4. Open `masterfile/masterfile.xlsx` in Excel so you can show before/after

## The flow (5 min)

### 0:00–0:30 — What this replaces
> "Hey Daniel — this is the Authorization Document Reader. Today a coordinator at Tutor Me gets an auth PDF over email, finds the student in the masterfile, and updates five specific columns plus appends to a running comments log. I've automated that. One command, one PDF, one row updated. I'll show you end-to-end on the sample you sent."

### 0:30–1:00 — Show the starting state
- Show `masterfile.xlsx` in Excel — "Two students: Aaron Mitchell, Elijah Brooks. That's it."
- Show `sample_pdfs/auth_alex_rivera.pdf` — "Here's the incoming auth. Alex Rivera, auth 99887766, 30 hours a month of academic coaching."

### 1:00–2:00 — Run it: Needs Review path
- In terminal:
  ```bash
  python process_auth.py sample_pdfs/auth_alex_rivera.pdf
  ```
- Narrate as output prints: extracted fields, exact UCI not found, fuzzy score low → routed to Needs Review
- Open masterfile in Excel, show the new **Needs Review** tab with the full diagnostic row
> "Alex isn't in the masterfile — the tool didn't guess, it logged the extraction and the reason. A coordinator reviews this tab at end of day. This is the handoff point."

### 2:00–3:00 — Run it: Happy path
- "Let's say the coordinator adds Alex to the masterfile. I've got a helper:"
  ```bash
  python demo/seed_student.py 1122334 "Alex Rivera" "Maria Rivera"
  ```
- Re-run the auth tool:
  ```bash
  python process_auth.py sample_pdfs/auth_alex_rivera.pdf
  ```
- Narrate: "Exact UCI match, 100 score, row 4 updated, backup created."
- Switch to Excel, hit refresh (or close/reopen the file), show Alex Rivera's row now has:
  - Authorization Comments: the stamped entry
  - Contract Service Date 1st Auth: 9/1/26 - 12/31/26
  - Current Auth Expiration Date: 12/31/26
  - Hours Per Month: 30 hours a month (9/1/26 - 12/31/26)
  - Authorization Status: Received

### 3:00–3:45 — The one tricky decision I want to walk through
- Open `src/matcher.py` in VS Code
- Point at the `STRONG_MATCH_THRESHOLD = 90.0` and `MARGIN_REQUIRED = 8.0` lines
> "The non-obvious call was here. I could've auto-matched on the top fuzzy score alone. But a wrong match silently mutates the wrong student's row — that's the one failure mode I cared about most. So: exact Client ID wins. Otherwise, fuzzy must score 90+ AND beat the runner-up by 8 points. Anything in between goes to Needs Review. Worse happy-path UX, zero silent corruption."

### 3:45–4:30 — Bonus: encrypted PDF
- "Daniel mentioned bonus points for encrypted PDFs — I've got it."
- Show `sample_pdfs/auth_alex_rivera_LOCKED.pdf` (password-protected)
  ```bash
  python process_auth.py sample_pdfs/auth_alex_rivera_LOCKED.pdf
  ```
  → skipped, Needs Review logs "encrypted, no password"
  ```bash
  python process_auth.py sample_pdfs/auth_alex_rivera_LOCKED.pdf --password tutorme123
  ```
  → decrypted and processed same as unlocked

### 4:30–5:00 — What I'd add next, what I stopped
> "Three things I'd add with another ten hours: OCR fallback for scanned PDFs using Gemini vision; an eval harness with a gold-set so prompt changes get regression-tested; and a watchfolder mode so coordinators don't have to run the CLI at all. I stopped where I did because the brief was explicit — 80% working beats broken 100%. Everything here runs clean end-to-end, handles the messy cases, and doesn't pretend to handle anything it can't. Happy to walk through any line on the follow-up call."

## Tips

- **Don't over-rehearse.** Brief says "we want to see how you think."
- **One stumble is fine.** A polished demo with a broken tool is on their red-flag list.
- **Keep terminal font large.** Zoom to 18pt+ so Loom viewers can read.
- **Show file paths in the terminal.** Run `pwd` once so they see you're actually in the project.
- **If Gemini 503s during the Loom**, say "Gemini's overloaded — the retry logic handles it, give it 10 seconds." That's a real-world quality signal.
