from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List

# Paramètres du découpage (étape 5 du TER)
MAX_WORDS_PER_CHUNK = 120
OVERLAP_WORDS = 20
MIN_WORDS_PER_CHUNK = 5


@dataclass
class Chunk:
    text: str
    index: int
    char_start: int
    char_end: int

    @property
    def word_count(self) -> int:
        return len(self.text.split())


def _split_by_paragraphs(text: str) -> List[Chunk]:
    """Découpe le texte en paragraphes (séparés par des sauts de ligne)."""
    chunks: List[Chunk] = []
    pattern = re.compile(r"[^\n]+(?:\n[^\n]+)*")
    for match in pattern.finditer(text):
        paragraph = match.group().strip()
        if not paragraph or len(paragraph.split()) < MIN_WORDS_PER_CHUNK:
            continue
        chunks.append(Chunk(
            text=paragraph,
            index=len(chunks),
            char_start=match.start(),
            char_end=match.end(),
        ))
    return chunks


def _split_by_sliding_window(
    text: str,
    max_words: int = MAX_WORDS_PER_CHUNK,
    overlap: int = OVERLAP_WORDS,
) -> List[Chunk]:
    """Découpe en fenêtre glissante — utilisé quand les paragraphes sont trop longs."""
    chunks: List[Chunk] = []
    words = text.split()
    if not words:
        return chunks
    step = max_words - overlap
    cursor_char = 0
    for i in range(0, len(words), step):
        window_words = words[i: i + max_words]
        if len(window_words) < MIN_WORDS_PER_CHUNK:
            continue
        chunk_text = " ".join(window_words)
        start = text.find(window_words[0], cursor_char)
        if start == -1:
            start = cursor_char
        end = start + len(chunk_text)
        chunks.append(Chunk(text=chunk_text, index=len(chunks), char_start=start, char_end=end))
        cursor_char = start + 1
        if i + max_words >= len(words):
            break
    return chunks


def chunk_text(
    text: str,
    max_words: int = MAX_WORDS_PER_CHUNK,
    overlap: int = OVERLAP_WORDS,
) -> List[Chunk]:
    """
    Découpe un texte en chunks pour l'embedding.
    On commence par les paragraphes, et on re-découpe en fenêtre glissante
    si un paragraphe dépasse max_words.
    """
    if not text or not text.strip():
        return []
    paragraphs = _split_by_paragraphs(text)
    if not paragraphs:
        return _split_by_sliding_window(text, max_words, overlap)
    final_chunks: List[Chunk] = []
    for para in paragraphs:
        if para.word_count <= max_words:
            final_chunks.append(para)
        else:
            for sub in _split_by_sliding_window(para.text, max_words, overlap):
                final_chunks.append(Chunk(
                    text=sub.text,
                    index=len(final_chunks),
                    char_start=para.char_start + sub.char_start,
                    char_end=para.char_start + sub.char_end,
                ))
    for i, ch in enumerate(final_chunks):
        ch.index = i
    return final_chunks
