"""Configuration pytest pour xMatch / XORIS.

Les variables d'environnement de test (bases temporaires, ChromaDB temporaire,
Ollama pointé sur un port fermé) sont définies AVANT tout import du backend,
car plusieurs modules lisent la configuration à l'import.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TOY = ROOT / "toy_dataset"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# ---------------------------------------------------------------------------
# Environnement isolé (aucune écriture dans les bases/collections réelles)
# ---------------------------------------------------------------------------
_TMP = Path(tempfile.mkdtemp(prefix="xmatch_tests_"))
os.environ["USERS_DB_URL"] = "sqlite:///" + (_TMP / "users.db").as_posix()
os.environ["HISTORY_DB_URL"] = "sqlite:///" + (_TMP / "history.db").as_posix()
os.environ["CHROMA_DIR"] = str(_TMP / "chroma_db")
os.environ["SECRET_KEY"] = "cle-de-test-uniquement-pour-pytest-0123456789"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"
os.environ["OLLAMA_HOST"] = "http://127.0.0.1:9"  # port fermé : Ollama absent
os.environ["OLLAMA_MODEL"] = "llama3.2:latest"
os.environ["OLLAMA_TIMEOUT"] = "2"
os.environ["OLLAMA_HEALTH_TIMEOUT"] = "0.3"
os.environ["OLLAMA_RETRIES"] = "0"
os.environ["OLLAMA_COOLDOWN"] = "60"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    """Nettoie les dossiers temporaires en fin de session."""
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def client():
    """Client FastAPI avec les bases initialisées (lifespan exécuté)."""
    from fastapi.testclient import TestClient

    from server import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def toy_dataset():
    """Textes du jeu de données jouet : offre + 3 CV."""
    jd = (TOY / "Offre.txt").read_text(encoding="utf-8")
    cvs = []
    for name in ("CV1_Frontend_React.txt", "CV2_Backend_Python.txt", "CV3_Data_Engineer.txt"):
        cvs.append({"name": name, "text": (TOY / name).read_text(encoding="utf-8")})
    return {"jd": jd, "cvs": cvs}


@pytest.fixture()
def register_user(client):
    """Fonction utilitaire : crée un utilisateur unique et retourne ses en-têtes."""

    def _register(prefix: str = "user") -> dict:
        suffix = uuid.uuid4().hex[:8]
        username = f"{prefix}_{suffix}"
        email = f"{username}@example.com"
        response = client.post(
            "/api/auth/register",
            json={"username": username, "email": email, "password": "motdepasse123"},
        )
        assert response.status_code == 201, response.text
        data = response.json()
        return {
            "username": username,
            "email": email,
            "token": data["access_token"],
            "headers": {"Authorization": f"Bearer {data['access_token']}"},
        }

    return _register
