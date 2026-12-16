"""Configuration centralisée du backend.

Charge le fichier ``backend/.env`` s'il existe, sans écraser les variables déjà
définies dans l'environnement (utile pour les tests et le déploiement).
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# override=False : les variables d'environnement existantes ont la priorité sur .env
load_dotenv(ENV_PATH, override=False)

DEFAULT_SECRET_KEY = "xoris-dev-secret-change-in-production"
DEFAULT_OLLAMA_HOST = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "llama3.2:latest"


def env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def env_int(name: str, default: int) -> int:
    try:
        return int(float(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def get_secret_key() -> str:
    """Clé de signature JWT (``SECRET_KEY`` ou ancien nom ``JWT_SECRET``)."""
    return env_str("SECRET_KEY", "") or env_str("JWT_SECRET", DEFAULT_SECRET_KEY)


def is_default_secret() -> bool:
    key = get_secret_key()
    return not key or key == DEFAULT_SECRET_KEY or key.startswith("change") or key.startswith("xoris-ter")


def generate_secret_key() -> str:
    return secrets.token_urlsafe(48)
