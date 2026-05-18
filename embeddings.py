from __future__ import annotations

from functools import lru_cache
from typing import List, Union

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity as sklearn_cosine


# ---------------------------------------------------------------------------
# Model configuration
# ---------------------------------------------------------------------------
# Multilingual-capable, lightweight model well-suited for CV/JD matching.
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


# ---------------------------------------------------------------------------
# Model loader (singleton via lru_cache)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """Load and cache the sentence-transformer model (loaded once per process)."""
    print(f"[embeddings] Loading model {MODEL_NAME}...")
    model = SentenceTransformer(MODEL_NAME)
    print(f"[embeddings] Model ready (dim = {model.get_sentence_embedding_dimension()})")
    return model


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def encode(texts: Union[str, List[str]]) -> np.ndarray:
    """Encode one or more text strings into L2-normalised embedding vectors."""
    model = get_model()

    # Single string: return a 1-D vector
    if isinstance(texts, str):
        embedding = model.encode(
            [texts],
            normalize_embeddings=True,  # L2 normalisation for cosine via dot product
            show_progress_bar=False,
        )
        return embedding[0]  # shape (dim,)

    # List of strings: return a 2-D matrix
    return model.encode(
        texts,
        normalize_embeddings=True,
        show_progress_bar=False,
    )


# ---------------------------------------------------------------------------
# Cosine similarity
# ---------------------------------------------------------------------------
def cosine(a: np.ndarray, b: np.ndarray) -> Union[float, np.ndarray]:
    """Compute cosine similarity between embedding vector(s) a and b.

    Returns a scalar when both inputs are single vectors, otherwise a matrix.
    """
    a = np.atleast_2d(a)
    b = np.atleast_2d(b)

    # sklearn handles broadcasting and returns (m, n)
    result = sklearn_cosine(a, b)

    # Scalar: (1, 1) -> float
    if result.shape == (1, 1):
        return float(result[0, 0])

    # Single query row: (1, n) -> 1-D array
    if result.shape[0] == 1:
        return result[0]

    return result


# ---------------------------------------------------------------------------
# Convenience helper
# ---------------------------------------------------------------------------
def similarity(text_a: str, text_b: str) -> float:
    """Return the cosine similarity score between two raw text strings."""
    vec_a = encode(text_a)
    vec_b = encode(text_b)
    return cosine(vec_a, vec_b)


# ---------------------------------------------------------------------------
# Smoke test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Similar sentences -> high score
    s1 = similarity(
        "I am a Python engineer with NLP experience.",
        "I work as a Python developer on NLP problems.",
    )
    # Unrelated sentences -> low score
    s2 = similarity(
        "I am a Python engineer with NLP experience.",
        "I enjoy playing football on weekends with friends.",
    )
    print(f"Similar sentences score : {s1:.3f}  (expected high, ~0.8)")
    print(f"Unrelated sentences score: {s2:.3f}  (expected low, <0.3)")
