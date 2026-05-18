from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from .chunking import Chunk
from .embeddings import cosine, encode


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SIMILARITY_THRESHOLD = 0.40  # Minimum score to form a highlight pair

# Pastel colour palette (background, border) cycled across highlight pairs
PASTEL_PALETTE = [
    ("#FFE5D9", "#F4B393"),  # Salmon
    ("#DEF5E5", "#A8C9B5"),  # Mint
    ("#E8DEF5", "#B8A4C9"),  # Lavender
    ("#FFF4BD", "#E8C547"),  # Yellow
    ("#FCD6D8", "#E89BA0"),  # Rose
    ("#D6EBF5", "#88BCD9"),  # Sky blue
    ("#F0E0CB", "#C9A87C"),  # Wheat
    ("#E5D9F2", "#9A7FB0"),  # Violet
]


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------
@dataclass
class HighlightPair:
    offre_chunk: Chunk
    cv_chunk: Chunk
    score: float
    color_bg: str
    color_border: str
    pair_id: int


# ---------------------------------------------------------------------------
# Pair detection
# ---------------------------------------------------------------------------
def find_highlight_pairs(
    offre_chunks: List[Chunk],
    cv_chunks: List[Chunk],
    threshold: float = SIMILARITY_THRESHOLD,
) -> List[HighlightPair]:
    """Identify the best-matching chunk pairs between a JD and a CV.

    Uses greedy one-to-one matching on a full similarity matrix.  Only pairs
    whose cosine score meets `threshold` are included.  Each chunk can appear
    in at most one pair (no reuse on either side).
    """
    if not offre_chunks or not cv_chunks:
        return []

    # Encode both sides
    offre_texts = [c.text for c in offre_chunks]
    cv_texts    = [c.text for c in cv_chunks]
    offre_emb   = encode(offre_texts)  # (m, dim)
    cv_emb      = encode(cv_texts)     # (n, dim)

    # Full (m, n) similarity matrix
    sim_matrix = cosine(offre_emb, cv_emb)
    sim_matrix = np.atleast_2d(sim_matrix)

    # Flatten and sort all (score, i, j) candidates descending
    pairs: List[HighlightPair] = []
    used_cv_indices = set()  # Track matched CV chunks

    candidates = []
    M, N = sim_matrix.shape
    for i in range(M):
        for j in range(N):
            candidates.append((float(sim_matrix[i, j]), i, j))
    candidates.sort(reverse=True)  # Best scores first

    used_offre_indices = set()

    pair_counter = 0
    for score, i, j in candidates:
        if score < threshold:
            break  # Remaining candidates are all below threshold
        # Skip if either chunk is already paired
        if i in used_offre_indices or j in used_cv_indices:
            continue

        color_bg, color_border = PASTEL_PALETTE[pair_counter % len(PASTEL_PALETTE)]

        pairs.append(HighlightPair(
            offre_chunk=offre_chunks[i],
            cv_chunk=cv_chunks[j],
            score=score,
            color_bg=color_bg,
            color_border=color_border,
            pair_id=pair_counter,
        ))

        used_offre_indices.add(i)
        used_cv_indices.add(j)
        pair_counter += 1

    return pairs


# ---------------------------------------------------------------------------
# HTML rendering
# ---------------------------------------------------------------------------
def render_text_with_highlights(
    text: str,
    chunks_to_highlight: List[tuple],
    side: str = "offre",
) -> str:
    """Render a document as HTML with coloured highlight spans for matched chunks.

    `chunks_to_highlight` is a list of (Chunk, bg_color, border_color, pair_id) tuples.
    `side` is used to build unique anchor IDs ('offre' or 'cv').
    """
    if not chunks_to_highlight:
        # No highlights: just escape and preserve newlines
        return text.replace("\n", "<br>")

    # Process chunks in order of their character position
    sorted_items = sorted(chunks_to_highlight, key=lambda x: x[0].char_start)

    html_parts = []
    cursor = 0

    for chunk, bg, border, pair_id in sorted_items:
        # Emit plain text before this highlight
        if chunk.char_start > cursor:
            before = text[cursor:chunk.char_start]
            html_parts.append(_escape_html(before).replace("\n", "<br>"))

        # Emit the highlighted span
        chunk_text = text[chunk.char_start:chunk.char_end]
        anchor_id = f"{side}-pair-{pair_id}"
        html_parts.append(
            f'<span class="tl-highlight" id="{anchor_id}" '
            f'data-pair="{pair_id}" '
            f'style="background-color: {bg}; '
            f'border-left: 3px solid {border}; '
            f'padding: 2px 6px; border-radius: 4px; '
            f'display: inline; margin: 1px 0;">'
            f'{_escape_html(chunk_text).replace(chr(10), "<br>")}'
            f'</span>'
        )
        cursor = chunk.char_end

    # Emit any remaining text after the last highlight
    if cursor < len(text):
        html_parts.append(_escape_html(text[cursor:]).replace("\n", "<br>"))

    return "".join(html_parts)


def _escape_html(s: str) -> str:
    """Escape the minimal set of HTML special characters."""
    return (
        s.replace("&", "&amp;")
         .replace("<", "&lt;")
         .replace(">", "&gt;")
    )
