"""Tests du nettoyage, du découpage en chunks et de la lecture PDF."""
from __future__ import annotations

from core.chunking import MAX_WORDS_PER_CHUNK, chunk_text
from core.pdf_reader import clear_pdf_cache, read_pdf
from core.preprocessing import clean_text
from pdf_factory import make_pdf


# ---------------------------------------------------------------------------
# clean_text
# ---------------------------------------------------------------------------
def test_clean_text_removes_ligatures_and_bullets():
    raw = "  O\ufb03ce  \ufb01nal\t\u2022 point 1\r\n\u201cCitation\u201d  "
    cleaned = clean_text(raw)
    assert "Office" in cleaned or "O\ufb03ce" not in cleaned
    assert "- point 1" in cleaned
    assert '"Citation"' in cleaned
    assert "\r" not in cleaned
    assert "  " not in cleaned


def test_clean_text_empty_and_whitespace():
    assert clean_text("") == ""
    assert clean_text("   \n\n\t  ") == ""


def test_clean_text_collapses_blank_lines():
    text = "Bloc 1\n\n\n\n\nBloc 2"
    assert clean_text(text) == "Bloc 1\n\nBloc 2"


# ---------------------------------------------------------------------------
# chunk_text
# ---------------------------------------------------------------------------
def test_chunk_text_paragraph_structure(toy_dataset):
    chunks = chunk_text(toy_dataset["jd"])
    assert len(chunks) >= 2
    assert [c.index for c in chunks] == list(range(len(chunks)))
    for chunk in chunks:
        assert chunk.text.strip()
        assert chunk.word_count >= 5
        assert 0 <= chunk.char_start < chunk.char_end <= len(toy_dataset["jd"])


def test_chunk_text_splits_long_paragraph():
    long_text = " ".join(f"mot{i}" for i in range(MAX_WORDS_PER_CHUNK * 3))
    chunks = chunk_text(long_text)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert chunk.word_count <= MAX_WORDS_PER_CHUNK
    # Fenêtre glissante : 20 mots de recouvrement entre deux chunks consécutifs
    assert chunks[0].text.split()[-20:] == chunks[1].text.split()[:20]


def test_chunk_text_empty():
    assert chunk_text("") == []
    assert chunk_text("   \n  ") == []


def test_chunk_text_sliding_window_when_no_paragraph():
    # Un paragraphe de moins de 5 mots est ignoré par le découpage par paragraphes
    chunks = chunk_text("un deux trois")
    assert all(c.word_count >= 1 for c in chunks)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def test_read_pdf_extracts_ascii_text():
    pdf = make_pdf("Python SQL NLP data engineer\nFastAPI Docker Git")
    text = read_pdf(pdf)
    assert "Python SQL NLP data engineer" in text
    assert "FastAPI Docker Git" in text


def test_read_pdf_cache_returns_same_text():
    clear_pdf_cache()
    pdf = make_pdf("Cache test PDF content")
    first = read_pdf(pdf)
    second = read_pdf(pdf)
    assert first == second
    assert "Cache test PDF content" in first


def test_read_pdf_invalid_bytes_returns_empty():
    clear_pdf_cache()
    assert read_pdf(b"not a pdf at all") == ""
    assert read_pdf(b"") == ""
