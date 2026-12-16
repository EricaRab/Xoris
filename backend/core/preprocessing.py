from __future__ import annotations

import re
import unicodedata

# Caractères spéciaux courants dans les PDFs qu'on remplace par leur équivalent ASCII
PDF_REPLACEMENTS = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl",
    "\ufb03": "ffi", "\ufb04": "ffl",
    "\u2022": "-", "\u25cf": "-",
    "\u2013": "-", "\u2014": "-",
    "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"',
    "\u00a0": " ", "\t": " ",
}


def clean_text(text: str) -> str:
    """Nettoie un texte brut (extrait de PDF ou saisi à la main) pour l'embedding."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    for old, new in PDF_REPLACEMENTS.items():
        text = text.replace(old, new)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ ]{2,}", " ", text)
    return text.strip()
