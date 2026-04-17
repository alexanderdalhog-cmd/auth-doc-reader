"""PDF text extraction with scan detection, password support, and a disk cache.

Tries pypdf first (fast, correct on clean text PDFs). Falls back to pdfplumber
for better table extraction. If both return empty, the PDF is almost certainly
a scan — we flag it and skip rather than bolt on OCR in a 4-hour scope.

Password-protected PDFs: the caller can pass a `password` string, or we look
up the filename in a passwords mapping (useful for batch runs with per-file
passwords).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError

CACHE_DIR = Path(__file__).parent.parent / ".cache" / "pdf_text"


@dataclass
class PdfText:
    path: Path
    text: str
    is_scanned: bool      # True if no text layer — tool should skip with warning
    is_encrypted: bool    # True if the PDF was encrypted when opened
    decrypt_failed: bool  # True if encrypted and no/wrong password supplied


def _cache_path(pdf_path: Path, password: str | None) -> Path:
    # Include password hash in the cache key so swapping the password re-runs
    pw_tag = ""
    if password:
        pw_tag = "-pw" + hashlib.sha256(password.encode()).hexdigest()[:6]
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:16]
    return CACHE_DIR / f"{pdf_path.stem}-{digest}{pw_tag}.txt"


def load_password_map(path: Path | None) -> dict[str, str]:
    """Optional JSON file mapping PDF filename -> password. e.g.
    {"auth_alex_rivera.pdf": "hunter2"}
    """
    if not path:
        return {}
    path = Path(path)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def extract_text(
    pdf_path: Path,
    password: str | None = None,
    use_cache: bool = True,
) -> PdfText:
    """Extract text from a PDF, using a content-addressed cache.

    If the PDF is encrypted and `password` decrypts it, we proceed normally.
    If encrypted and no password (or wrong password), we return with
    decrypt_failed=True so the CLI can route to Needs Review.
    """
    pdf_path = Path(pdf_path)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = _cache_path(pdf_path, password)

    if use_cache and cached.exists():
        text = cached.read_text(encoding="utf-8")
        return PdfText(path=pdf_path, text=text, is_scanned=not text.strip(),
                       is_encrypted=False, decrypt_failed=False)

    reader = PdfReader(str(pdf_path))
    is_encrypted = reader.is_encrypted
    decrypt_failed = False
    if is_encrypted:
        result = reader.decrypt(password or "")
        if result == 0:  # pypdf: 0 = failed
            return PdfText(path=pdf_path, text="", is_scanned=False,
                           is_encrypted=True, decrypt_failed=True)

    try:
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    except FileNotDecryptedError:
        return PdfText(path=pdf_path, text="", is_scanned=False,
                       is_encrypted=True, decrypt_failed=True)

    if len(text.strip()) < 50:
        text = _extract_with_pdfplumber(pdf_path, password)

    cached.write_text(text, encoding="utf-8")
    return PdfText(path=pdf_path, text=text, is_scanned=not text.strip(),
                   is_encrypted=is_encrypted, decrypt_failed=False)


def _extract_with_pdfplumber(pdf_path: Path, password: str | None) -> str:
    parts: list[str] = []
    kwargs = {"password": password} if password else {}
    with pdfplumber.open(str(pdf_path), **kwargs) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            for table in page.extract_tables() or []:
                for row in table:
                    parts.append(" | ".join((cell or "").strip() for cell in row))
            if page_text:
                parts.append(page_text)
    return "\n\n".join(parts)
