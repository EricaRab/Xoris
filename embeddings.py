from __future__ import annotations

from functools import lru_cache
from typing import List, Union

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity as sklearn_cosine

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    print(f"[embeddings] Loading model {MODEL_NAME}...")
    model = SentenceTransformer(MODEL_NAME)
    print(f"[embeddings] Model ready (dim={model.get_sentence_embedding_dimension()})")
    return model


def encode(texts: Union[str, List[str]]) -> np.ndarray:
    model = get_model()
    if isinstance(texts, str):
        return model.encode([texts], normalize_embeddings=True, show_progress_bar=False)[0]
    return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)


def cosine(a: np.ndarray, b: np.ndarray) -> Union[float, np.ndarray]:
    a = np.atleast_2d(a)
    b = np.atleast_2d(b)
    result = sklearn_cosine(a, b)
    if result.shape == (1, 1):
        return float(result[0, 0])
    if result.shape[0] == 1:
        return result[0]
    return result


def similarity(text_a: str, text_b: str) -> float:
    return cosine(encode(text_a), encode(text_b))
