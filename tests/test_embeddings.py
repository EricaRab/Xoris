"""Tests des embeddings et de la similarité cosinus (modèle réel, CPU)."""
from __future__ import annotations

import numpy as np
import pytest

from core import embeddings


def test_model_is_loaded_once():
    model1 = embeddings.get_model()
    model2 = embeddings.get_model()
    assert model1 is model2
    assert embeddings.model_name()


def test_encode_single_and_batch():
    single = embeddings.encode("Python data engineer")
    assert single.shape == (384,)
    assert single.dtype == np.float32
    assert np.linalg.norm(single) == pytest.approx(1.0, abs=1e-4)

    batch = embeddings.encode(["Python data engineer", "React frontend", "SQL database"])
    assert batch.shape == (3, 384)
    norms = np.linalg.norm(batch, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-4)
    # Même texte → même vecteur (déterminisme)
    assert np.allclose(batch[0], single, atol=1e-5)


def test_encode_empty_list():
    empty = embeddings.encode([])
    assert empty.shape[0] == 0


def test_cosine_vector_and_matrix():
    a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    b = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    c = np.array([-1.0, 0.0, 0.0], dtype=np.float32)
    d = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    assert embeddings.cosine(a, b) == pytest.approx(1.0)
    assert embeddings.cosine(a, c) == pytest.approx(-1.0)
    assert embeddings.cosine(a, d) == pytest.approx(0.0)

    # Non normalisé : le cosinus reste correct
    assert embeddings.cosine(np.array([2.0, 0.0]), np.array([5.0, 0.0])) == pytest.approx(1.0)
    # Vecteur nul : 0 sans NaN
    assert embeddings.cosine(np.zeros(3), a) == pytest.approx(0.0)

    matrix = embeddings.cosine(np.stack([a, d]), np.stack([b, c]))
    assert matrix.shape == (2, 2)
    assert matrix[0, 0] == pytest.approx(1.0)
    assert matrix[1, 1] == pytest.approx(0.0)

    # Un vecteur face à une matrice → vecteur 1D
    vec = embeddings.cosine(a, np.stack([b, d]))
    assert vec.shape == (2,)
    assert vec[0] == pytest.approx(1.0)


def test_cosine_dimension_mismatch_raises():
    with pytest.raises(ValueError):
        embeddings.cosine(np.zeros(3), np.zeros(4))


def test_semantic_similarity_ordering():
    jd = "Looking for a Python data engineer with NLP, embeddings and SQL skills."
    good = "Python data engineer experienced in NLP embeddings, SQL and data pipelines."
    bad = "Frontend designer skilled in illustration and branding."
    assert embeddings.similarity(jd, good) > embeddings.similarity(jd, bad)
