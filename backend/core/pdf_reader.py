"""Extraction de texte depuis un PDF.

Stratégie : pdfplumber (bonne conservation de la mise en page) puis pypdf en
repli. Les résultats sont mis en cache en mémoire par empreinte SHA-256 des
octets du fichier : ré-analyser un même CV/JD sans avoir à re-parser le PDF.
"""
from __future__ import annotations

import hashlib
import io
from functools import lru_cache
from pathlib import Path
from typing import Union

Source = Union[str, Path, bytes, io.BytesIO]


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


def _extract_from_bytes(raw: bytes) -> str:
    try:
        text = _read_with_pdfplumber(raw)
        if text and text.strip():
            return text
    except Exception as e:
        print(f"[pdf_reader] pdfplumber a échoué : {e}, essai avec pypdf...")
    try:
        return _read_with_pypdf(raw) or ""
    except Exception as e:
        print(f"[pdf_reader] pypdf a aussi échoué : {e}")
        return ""


@lru_cache(maxsize=64)
def _extract_cached(digest: str, raw: bytes) -> str:
    # ``digest`` fait partie de la clé pour éviter de hacher de gros contenus à chaque appel.
    return _extract_from_bytes(raw)


def read_pdf(source: Source) -> str:
    """Lit un PDF et retourne le texte extrait (pdfplumber puis pypdf)."""
    if isinstance(source, (str, Path)):
        raw = Path(source).read_bytes()
    elif isinstance(source, bytes):
        raw = source
    elif hasattr(source, "read"):
        raw = source.read()
        if isinstance(raw, str):
            raw = raw.encode("utf-8", errors="replace")
    else:
        raise TypeError("Source PDF non supportée")

    if not raw:
        return ""
    digest = hashlib.sha256(raw).hexdigest()
    return _extract_cached(digest, raw)


def clear_pdf_cache() -> None:
    _extract_cached.cache_clear()
