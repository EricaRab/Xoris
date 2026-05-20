from __future__ import annotations

import io
from pathlib import Path
from typing import Union


def _read_with_pdfplumber(source: Union[str, Path, bytes, io.BytesIO]) -> str:
    import pdfplumber
    if isinstance(source, bytes):
        source = io.BytesIO(source)
    pages_text = []
    with pdfplumber.open(source) as pdf:
        for page in pdf.pages:
            pages_text.append(page.extract_text() or "")
    return "\n\n".join(pages_text)


def _read_with_pypdf(source: Union[str, Path, bytes, io.BytesIO]) -> str:
    from pypdf import PdfReader
    if isinstance(source, bytes):
        source = io.BytesIO(source)
    reader = PdfReader(source)
    return "\n\n".join(page.extract_text() or "" for page in reader.pages)


def read_pdf(source: Union[str, Path, bytes, io.BytesIO]) -> str:
    if hasattr(source, "read") and not isinstance(source, io.BytesIO):
        source = source.read()
    try:
        text = _read_with_pdfplumber(source)
        if text and text.strip():
            return text
    except Exception as e:
        print(f"[pdf_reader] pdfplumber error: {e}, trying pypdf...")
    try:
        return _read_with_pypdf(source) or ""
    except Exception as e:
        print(f"[pdf_reader] pypdf error: {e}")
        return ""
