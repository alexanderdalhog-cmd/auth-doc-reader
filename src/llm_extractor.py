"""Gemini structured-output extraction of auth fields from PDF text.

Single-prompt per document. Gemini's response_schema guarantees the output
conforms to our pydantic ExtractedAuth model, so we avoid a second
validation round-trip.

Why Gemini: free tier (1500 req/day on Flash) is plenty for a 4-PDF test and
the dev loop, and its JSON-mode with pydantic schemas is one call. Trade-off
noted in the write-up: Claude tool-use is equally capable; picked Gemini
purely for zero-cost dev.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from .schema import ExtractedAuth

CACHE_DIR = Path(__file__).parent.parent / ".cache" / "llm"
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRIES = 5

SYSTEM_PROMPT = """You extract structured authorization data from \
"Authorization to Provide Services" PDFs (California Regional Center / \
school district format).

Rules:
- Return a single JSON object matching the provided schema.
- Normalize names: "LAST, FIRST" -> "First Last". Title-case ALL CAPS input.
- Dates as ISO (YYYY-MM-DD). If a date is ambiguous, pick the most likely \
interpretation and lower your confidence.
- Hours: put the authorized monthly figure in `hours_per_month`. If the PDF \
states a different cadence (weekly, total across period), put the raw phrase \
in `hours_period_notes`.
- Set `confidence`:
    * high   = every critical field (student name, auth #, start, end, hours) \
is unambiguous.
    * medium = one field required mild interpretation.
    * low    = any critical field is missing or highly ambiguous.
- Always fill `warnings` with any field you guessed, omitted, or found \
suspicious.
- Do not hallucinate fields that aren't on the page. Use null for unknowns."""


def _client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")
    return genai.Client(api_key=api_key)


def _cache_key(pdf_text: str, model: str) -> Path:
    digest = hashlib.sha256((model + "||" + pdf_text).encode("utf-8")).hexdigest()[:20]
    return CACHE_DIR / f"{digest}.json"


def _load_cached(pdf_text: str, model: str) -> ExtractedAuth | None:
    path = _cache_key(pdf_text, model)
    if path.exists():
        return ExtractedAuth.model_validate(json.loads(path.read_text(encoding="utf-8")))
    return None


def _save_cached(pdf_text: str, model: str, auth: ExtractedAuth) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_key(pdf_text, model)
    path.write_text(auth.model_dump_json(), encoding="utf-8")


def _call_with_retry(client: genai.Client, model: str, pdf_text: str):
    """Retry on transient 429/5xx with exponential backoff."""
    last_err: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            return client.models.generate_content(
                model=model,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=ExtractedAuth,
                    temperature=0.0,
                ),
                contents=(
                    "Extract the authorization fields from this PDF text:\n\n"
                    "-----BEGIN PDF TEXT-----\n"
                    f"{pdf_text}\n"
                    "-----END PDF TEXT-----"
                ),
            )
        except genai_errors.APIError as e:
            last_err = e
            status = getattr(e, "code", None) or getattr(e, "status_code", None)
            if status not in RETRY_STATUS or attempt == MAX_RETRIES - 1:
                raise
            # Exponential backoff: 2, 4, 8, 16, 32 seconds (capped at 30)
            backoff = min(2 ** (attempt + 1), 30)
            print(f"    [llm] transient {status}; retrying in {backoff}s (attempt {attempt+1}/{MAX_RETRIES})...")
            time.sleep(backoff)
    raise last_err  # pragma: no cover


def extract(pdf_text: str, model: str | None = None, use_cache: bool = True) -> ExtractedAuth:
    """Call Gemini with the PDF text, return a validated ExtractedAuth.

    Cached by (model, pdf_text_hash) so reruns are free and offline.
    """
    model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

    if use_cache:
        cached = _load_cached(pdf_text, model)
        if cached is not None:
            return cached

    client = _client()
    resp = _call_with_retry(client, model, pdf_text)

    parsed = resp.parsed
    if isinstance(parsed, ExtractedAuth):
        result = parsed
    elif isinstance(parsed, dict):
        result = ExtractedAuth.model_validate(parsed)
    else:
        raise RuntimeError(
            f"Gemini returned an unexpected response: {type(parsed).__name__}\n"
            f"Raw text: {resp.text[:400] if resp.text else '(empty)'}"
        )
    _save_cached(pdf_text, model, result)
    return result


def extract_from_file(pdf_text_file: Path, model: str | None = None) -> ExtractedAuth:
    return extract(Path(pdf_text_file).read_text(encoding="utf-8"), model=model)
