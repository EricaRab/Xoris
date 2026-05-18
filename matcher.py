from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np

from .chunking import Chunk, chunk_text
from .embeddings import cosine, encode
from .preprocessing import clean_text


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------
@dataclass
class CVMatch:
    name: str
    raw_text: str
    chunks: List[Chunk]
    chunk_scores: np.ndarray
    global_score: float
    best_chunk: Optional[Chunk] = None
    rank: int = 0

    def top_k_chunks(self, k: int = 3) -> List[tuple]:
        """Return the k highest-scoring (chunk, score) pairs for this CV."""
        if len(self.chunks) == 0:
            return []
        # argsort ascending, take last k, reverse for descending order
        indices = np.argsort(self.chunk_scores)[-k:][::-1]
        return [(self.chunks[i], float(self.chunk_scores[i])) for i in indices]


@dataclass
class MatchResult:
    offre_text: str
    offre_chunks: List[Chunk]
    offre_embedding: np.ndarray
    cv_matches: List[CVMatch] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Single CV matching
# ---------------------------------------------------------------------------
def match_cv(
    name: str,
    cv_text: str,
    offre_embedding: np.ndarray,
) -> CVMatch:
    """Compute the similarity between a single CV and a pre-encoded job description.

    Returns a CVMatch with per-chunk scores and the best-matching chunk identified.
    """
    # Clean raw text
    cleaned = clean_text(cv_text)

    # Chunk the cleaned CV
    chunks = chunk_text(cleaned)

    # Return an empty match if no chunks could be produced
    if not chunks:
        return CVMatch(
            name=name,
            raw_text=cleaned,
            chunks=[],
            chunk_scores=np.array([]),
            global_score=0.0,
            best_chunk=None,
        )

    # Encode all chunks in a single batch call
    chunk_texts = [c.text for c in chunks]
    chunk_embeddings = encode(chunk_texts)  # shape (n_chunks, dim)

    # Cosine similarity between the JD embedding and each chunk
    scores = cosine(offre_embedding, chunk_embeddings)
    scores = np.asarray(scores).flatten()  # Ensure 1-D

    # Identify the best-matching chunk
    best_idx = int(np.argmax(scores))
    best_chunk = chunks[best_idx]
    global_score = float(scores[best_idx])

    return CVMatch(
        name=name,
        raw_text=cleaned,
        chunks=chunks,
        chunk_scores=scores,
        global_score=global_score,
        best_chunk=best_chunk,
    )


# ---------------------------------------------------------------------------
# Multi-CV ranking
# ---------------------------------------------------------------------------
def rank_cvs(
    offre_text: str,
    cv_inputs: List[dict],
) -> MatchResult:
    """Rank a list of CVs against a job description using embedding similarity.

    Each entry in cv_inputs must have 'name' (str) and 'text' (str) keys.
    Returns a MatchResult with CVs sorted by descending global_score.
    """
    # Preprocess the job description
    cleaned_offre = clean_text(offre_text)
    offre_chunks = chunk_text(cleaned_offre)

    # Encode the whole JD as a single vector for per-CV comparison
    offre_emb = encode(cleaned_offre)

    # Match each CV against the JD
    cv_matches: List[CVMatch] = []
    for cv in cv_inputs:
        match = match_cv(
            name=cv["name"],
            cv_text=cv["text"],
            offre_embedding=offre_emb,
        )
        cv_matches.append(match)

    # Sort by descending score
    cv_matches.sort(key=lambda m: m.global_score, reverse=True)

    # Assign rank (1-based)
    for i, m in enumerate(cv_matches, start=1):
        m.rank = i

    return MatchResult(
        offre_text=cleaned_offre,
        offre_chunks=offre_chunks,
        offre_embedding=offre_emb,
        cv_matches=cv_matches,
    )


# ---------------------------------------------------------------------------
# CLI smoke test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    from pathlib import Path

    data_dir = Path(__file__).parent.parent / "data"
    offre_text = (data_dir / "Offre.txt").read_text(encoding="utf-8")

    cv_inputs = []
    for name in ["CV1.txt", "CV2.txt", "CV3.txt"]:
        cv_inputs.append({
            "name": name,
            "text": (data_dir / name).read_text(encoding="utf-8"),
        })

    print("Running pipeline...\n")
    result = rank_cvs(offre_text, cv_inputs)

    print("=" * 60)
    print("RANKING RESULTS")
    print("=" * 60)
    for cv in result.cv_matches:
        print(f"\n#{cv.rank}. {cv.name}")
        print(f"   Global score       : {cv.global_score:.4f}")
        print(f"   Number of chunks   : {len(cv.chunks)}")
        print(f"   Best chunk (index) : {cv.best_chunk.index}")
        print(f"   Excerpt            : {cv.best_chunk.text[:120]}...")
