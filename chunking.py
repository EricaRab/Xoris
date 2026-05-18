from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List


# ---------------------------------------------------------------------------
# Chunking parameters
# ---------------------------------------------------------------------------
MAX_WORDS_PER_CHUNK = 120  # Maximum words per chunk
OVERLAP_WORDS       = 20   # Overlap between consecutive sliding-window chunks
MIN_WORDS_PER_CHUNK = 5    # Chunks shorter than this are discarded


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------
@dataclass
class Chunk:
    text: str
    index: int
    char_start: int
    char_end: int

    @property
    def word_count(self) -> int:
        """Return the number of whitespace-separated tokens in this chunk."""
        return len(self.text.split())


# ---------------------------------------------------------------------------
# Paragraph-based splitting
# ---------------------------------------------------------------------------
def _split_by_paragraphs(text: str) -> List[Chunk]:
    """Split text into chunks at paragraph boundaries (blank-line separators)."""
    chunks: List[Chunk] = []
    # Match contiguous non-empty lines as a paragraph block
    pattern = re.compile(r"[^\n]+(?:\n[^\n]+)*")

    for idx, match in enumerate(pattern.finditer(text)):
        paragraph = match.group().strip()
        if not paragraph:
            continue

        # Discard trivially short paragraphs
        if len(paragraph.split()) < MIN_WORDS_PER_CHUNK:
            continue

        chunks.append(Chunk(
            text=paragraph,
            index=len(chunks),  # Will be re-indexed later
            char_start=match.start(),
            char_end=match.end(),
        ))

    return chunks


# ---------------------------------------------------------------------------
# Sliding-window splitting
# ---------------------------------------------------------------------------
def _split_by_sliding_window(
    text: str,
    max_words: int = MAX_WORDS_PER_CHUNK,
    overlap: int = OVERLAP_WORDS,
) -> List[Chunk]:
    """Split text into overlapping fixed-size word windows."""
    chunks: List[Chunk] = []
    words = text.split()
    if not words:
        return chunks

    step = max_words - overlap  # Advance by this many words each iteration
    cursor_char = 0             # Track character position for char_start/char_end

    for i in range(0, len(words), step):
        window_words = words[i : i + max_words]
        if len(window_words) < MIN_WORDS_PER_CHUNK:
            continue

        chunk_text = " ".join(window_words)
        # Locate the chunk's start position in the original string
        start = text.find(window_words[0], cursor_char)
        if start == -1:  # Fallback: advance cursor linearly
            start = cursor_char
        end = start + len(chunk_text)

        chunks.append(Chunk(
            text=chunk_text,
            index=len(chunks),
            char_start=start,
            char_end=end,
        ))
        cursor_char = start + 1  # Move cursor past this window's start

        # Stop after the last window
        if i + max_words >= len(words):
            break

    return chunks


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def chunk_text(
    text: str,
    max_words: int = MAX_WORDS_PER_CHUNK,
    overlap: int = OVERLAP_WORDS,
) -> List[Chunk]:
    """Chunk a document into semantically meaningful segments.

    Uses paragraph boundaries when available; falls back to a sliding window
    for dense text. Paragraphs that exceed max_words are sub-chunked.
    """
    if not text or not text.strip():
        return []

    paragraphs = _split_by_paragraphs(text)

    # No paragraph structure detected: use sliding window on the whole text
    if not paragraphs:
        return _split_by_sliding_window(text, max_words, overlap)

    # Process each paragraph; sub-chunk those that exceed the word limit
    final_chunks: List[Chunk] = []
    for para in paragraphs:
        if para.word_count <= max_words:
            final_chunks.append(para)
        else:
            # Sub-chunk the oversized paragraph with a sliding window
            sub_chunks = _split_by_sliding_window(para.text, max_words, overlap)
            for sub in sub_chunks:
                final_chunks.append(Chunk(
                    text=sub.text,
                    index=len(final_chunks),
                    char_start=para.char_start + sub.char_start,
                    char_end=para.char_start + sub.char_end,
                ))

    # Re-assign sequential indices
    for i, ch in enumerate(final_chunks):
        ch.index = i

    return final_chunks


# ---------------------------------------------------------------------------
# Smoke test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    sample = """Profile
Python developer with 3 years of NLP experience.

Skills
Proficient in Python, numpy, pandas. Strong knowledge of embeddings
and cosine similarity. Experience with FastAPI and Git.

Experience
6-month internship at a research laboratory."""

    chunks = chunk_text(sample)
    print(f"Chunks found: {len(chunks)}\n")
    for c in chunks:
        print(f"[Chunk {c.index}] ({c.word_count} words, char {c.char_start}-{c.char_end})")
        print(f"  -> {c.text[:80]}...")
        print()
