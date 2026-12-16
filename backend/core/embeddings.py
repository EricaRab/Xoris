"""Génération des embeddings avec Sentence-Transformers (all-MiniLM-L6-v2).

Le modèle est chargé paresseusement (une seule fois) puis réutilisé pour tous les
appels. Les vecteurs sont normalisés L2 afin que la similarité cosinus soit un
simple produit scalaire. Un verrou sérialise les appels au modèle : sur CPU,
lancer plusieurs encodages en parallèle ralentit l'ensemble et peut saturer la
mémoire.

La similarité cosinus est implémentée avec NumPy uniquement (pas de dépendance
scikit-learn pour le calcul).
"""
from __future__ import annotations

import os
import threading
from functools import lru_cache
from typing import List, Union

import numpy as np

import config  # noqa: F401  (charge .env)

DEFAULT_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def model_name() -> str:
    """Nom du modèle d'embeddings (surchargeable via ``EMBED_MODEL``)."""
    return os.getenv("EMBED_MODEL", DEFAULT_MODEL_NAME)


@lru_cache(maxsize=1)
def get_model():
    """Charge le modèle Sentence-Transformers une seule fois (lazy loading)."""
    from sentence_transformers import SentenceTransformer

    name = model_name()
    print(f"[embeddings] Chargement du modèle {name}...")
    device = os.getenv("EMBED_DEVICE") or None
    kwargs = {"device": device} if device else {}
    model = SentenceTransformer(name, **kwargs)
    getter = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
    dim = getter()
    print(f"[embeddings] Modèle prêt (dim={dim}, device={model.device})")
    return model


_model_lock = threading.RLock()


def clear_model_cache() -> None:
    """Libère le modèle en mémoire (utile pour les tests ou un changement de modèle)."""
    get_model.cache_clear()


def _encode_items(items: List[str], batch_size: int) -> np.ndarray:
    with _model_lock:
        model = get_model()
        matrix = model.encode(
            items,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
            batch_size=batch_size,
        )
    matrix = np.asarray(matrix, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    return matrix


def encode(texts: Union[str, List[str]], batch_size: int = 32) -> np.ndarray:
    """Transforme un texte ou une liste de textes en embeddings normalisés L2.

    - une chaîne → vecteur 1D de forme ``(dim,)`` ;
    - une liste de chaînes → matrice 2D de forme ``(n, dim)``.
    """
    if isinstance(texts, str):
        return _encode_items([texts], batch_size)[0]

    items = [str(t) if t is not None else "" for t in texts]
    if not items:
        return np.zeros((0, 0), dtype=np.float32)
    return _encode_items(items, batch_size)


def cosine(a: np.ndarray, b: np.ndarray):
    """Similarité cosinus entre vecteurs ou matrices d'embeddings.

    Retourne un ``float`` pour deux vecteurs, un vecteur 1D si l'un des deux
    opérandes est un vecteur, une matrice 2D sinon.
    """
    a_arr = np.asarray(a, dtype=np.float32)
    b_arr = np.asarray(b, dtype=np.float32)

    a_vec = a_arr.ndim == 1
    b_vec = b_arr.ndim == 1
    a_2d = np.atleast_2d(a_arr)
    b_2d = np.atleast_2d(b_arr)

    if a_2d.shape[1] != b_2d.shape[1]:
        raise ValueError(f"Dimensions incompatibles : {a_2d.shape[1]} vs {b_2d.shape[1]}")

    # Les vecteurs issus de encode() sont déjà normalisés, mais on reste correct
    # pour des vecteurs quelconques (caches, tests).
    a_norm = np.linalg.norm(a_2d, axis=1, keepdims=True)
    b_norm = np.linalg.norm(b_2d, axis=1, keepdims=True)
    a_unit = np.divide(a_2d, a_norm, out=np.zeros_like(a_2d), where=a_norm > 0)
    b_unit = np.divide(b_2d, b_norm, out=np.zeros_like(b_2d), where=b_norm > 0)
    result = np.clip(a_unit @ b_unit.T, -1.0, 1.0)

    if a_vec and b_vec:
        return float(result[0, 0])
    if a_vec:
        return result[0]
    if b_vec:
        return result[:, 0]
    return result


def similarity(text_a: str, text_b: str) -> float:
    """Similarité cosinus entre deux textes (encodés ensemble en un seul batch)."""
    vectors = encode([text_a, text_b])
    return float(cosine(vectors[0], vectors[1]))
