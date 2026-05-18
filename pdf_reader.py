from __future__ import annotations

import io
from pathlib import Path
from typing import Union


# ---------------------------------------------------------------------------
# pdfplumber backend
# ---------------------------------------------------------------------------
def _read_with_pdfplumber(source: Union[str, Path, bytes, io.BytesIO]) -> str:
    """Extract text from a PDF using pdfplumber (preferred backend)."""
    import pdfplumber  # Optional dependency

    # Accept raw bytes
    if isinstance(source, bytes):
        source = io.BytesIO(source)

    pages_text = []
    with pdfplumber.open(source) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            pages_text.append(page_text)

    # Join pages with a blank line separator
    return "\n\n".join(pages_text)


# ---------------------------------------------------------------------------
# pypdf backend (fallback)
# ---------------------------------------------------------------------------
def _read_with_pypdf(source: Union[str, Path, bytes, io.BytesIO]) -> str:
    """Extract text from a PDF using pypdf (fallback backend)."""
    from pypdf import PdfReader

    if isinstance(source, bytes):
        source = io.BytesIO(source)

    reader = PdfReader(source)
    pages_text = []
    for page in reader.pages:
        pages_text.append(page.extract_text() or "")

    return "\n\n".join(pages_text)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def read_pdf(source: Union[str, Path, bytes, io.BytesIO]) -> str:
    """Extract plain text from a PDF file.

    Tries pdfplumber first; falls back to pypdf if pdfplumber fails or returns
    empty text. Returns an empty string if both backends fail.
    """
    # Normalise file-like objects to BytesIO
    if hasattr(source, "read") and not isinstance(source, io.BytesIO):
        source = source.read()

    # Primary backend
    try:
        text = _read_with_pdfplumber(source)
        if text and text.strip():
            return text
    except Exception as e:
        print(f"[pdf_reader] pdfplumber error: {e}, trying pypdf...")

    # Fallback backend
    try:
        text = _read_with_pypdf(source)
        return text or ""
    except Exception as e:
        print(f"[pdf_reader] pypdf error: {e}")
        return ""


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python core/pdf_reader.py <path_to_file.pdf>")
        sys.exit(1)

    pdf_path = sys.argv[1]
    text = read_pdf(pdf_path)
    print(f"Characters extracted: {len(text)}")
    print(f"--- First 500 characters ---\n{text[:500]}")
