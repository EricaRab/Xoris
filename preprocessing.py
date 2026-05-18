from __future__ import annotations

import re
import unicodedata


# ---------------------------------------------------------------------------
# Character normalisation map for common PDF extraction artefacts
# ---------------------------------------------------------------------------
PDF_REPLACEMENTS = {
    "\ufb00": "ff",   # ff ligature
    "\ufb01": "fi",   # fi ligature
    "\ufb02": "fl",   # fl ligature
    "\ufb03": "ffi",  # ffi ligature
    "\ufb04": "ffl",  # ffl ligature
    "\u2022": "-",    # bullet •
    "\u25cf": "-",    # filled circle ●
    "\u2013": "-",    # en dash
    "\u2014": "-",    # em dash
    "\u2018": "'",    # left single quote
    "\u2019": "'",    # right single quote
    "\u201c": '"',    # left double quote
    "\u201d": '"',    # right double quote
    "\u00a0": " ",    # non-breaking space
    "\t":     " ",    # tab
}


# ---------------------------------------------------------------------------
# Text cleaning
# ---------------------------------------------------------------------------
def clean_text(text: str) -> str:
    """Normalise raw text extracted from a document.

    Steps applied in order:
    1. Unicode NFKC normalisation
    2. PDF ligature and special-character replacement
    3. Line-ending standardisation (CRLF -> LF)
    4. Trailing whitespace removal per line
    5. Collapse runs of 3+ blank lines to a single blank line
    6. Collapse runs of 2+ spaces to a single space
    """
    if not text:
        return ""

    # Unicode normalisation
    text = unicodedata.normalize("NFKC", text)

    # Replace PDF artefacts
    for old, new in PDF_REPLACEMENTS.items():
        text = text.replace(old, new)

    # Standardise line endings
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Strip trailing whitespace from every line
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)

    # Collapse excessive blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)

    # Collapse multiple spaces
    text = re.sub(r"[ ]{2,}", " ", text)

    return text.strip()


# ---------------------------------------------------------------------------
# Smoke test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    dirty = """  Technical skills


            - Python\t\t and   FastAPI
        \r\n
        - NLP - embeddings - cosine similarity

        """
    print("=== BEFORE ===")
    print(repr(dirty))
    print("\n=== AFTER ===")
    print(repr(clean_text(dirty)))
