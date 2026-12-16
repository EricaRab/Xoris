"""
Deux bases SQLite séparées :
  - users.db   → authentification (table users)
  - history.db → historique des analyses (table analyses)
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import (
    Column, DateTime, Integer, String, Text,
    create_engine, event,
)
from sqlalchemy.orm import DeclarativeBase, sessionmaker

import config  # noqa: F401  (charge .env avant lecture des URLs)


def _utcnow_naive() -> datetime:
    """Horodatage UTC naïf, compatible avec les colonnes DATETIME existantes."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Chemins des bases — configurables via variables d'environnement
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_DB_URL = os.getenv("USERS_DB_URL", f"sqlite:///{BASE_DIR}/users.db")
HISTORY_DB_URL = os.getenv("HISTORY_DB_URL", f"sqlite:///{BASE_DIR}/history.db")


# ---------------------------------------------------------------------------
# Engines
# ---------------------------------------------------------------------------
users_engine = create_engine(USERS_DB_URL, connect_args={"check_same_thread": False})
history_engine = create_engine(HISTORY_DB_URL, connect_args={"check_same_thread": False})


def _enable_wal(dbapi_conn, _connection_record):
    cursor = dbapi_conn.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()


# Mode WAL pour de meilleures lectures concurrentes sur SQLite
for _engine in (users_engine, history_engine):
    event.listen(_engine, "connect", _enable_wal)

UsersSession = sessionmaker(bind=users_engine, autocommit=False, autoflush=False)
HistorySession = sessionmaker(bind=history_engine, autocommit=False, autoflush=False)


# ---------------------------------------------------------------------------
# ORM
# ---------------------------------------------------------------------------
class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(128), unique=True, nullable=False, index=True)
    hashed_password = Column(String(256), nullable=False)
    created_at = Column(DateTime, default=_utcnow_naive)
    is_active = Column(Integer, default=1)  # 1 = actif, 0 = désactivé


class Analysis(Base):
    __tablename__ = "analyses"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)  # clé logique vers users.db
    job_title = Column(String(256), default="")
    department = Column(String(128), default="")
    experience_level = Column(String(64), default="")
    jd_snippet = Column(Text, default="")  # premiers 300 caractères de l'offre
    cv_name = Column(String(256), default="")
    overall_score = Column(Integer, default=0)
    match_label = Column(String(64), default="")
    result_json = Column(Text, default="")  # résultat complet au format JSON
    llm_used = Column(Integer, default=0)  # 0/1
    created_at = Column(DateTime, default=_utcnow_naive)
    # Hash pour le cache LLM persistant (même paire CV + JD)
    content_hash = Column(String(64), default="", index=True)


# ---------------------------------------------------------------------------
# Création des tables
# ---------------------------------------------------------------------------
def init_db() -> None:
    """Crée les tables si elles n'existent pas encore."""
    User.__table__.create(bind=users_engine, checkfirst=True)
    Analysis.__table__.create(bind=history_engine, checkfirst=True)
    print("[db] Tables prêtes — users.db + history.db")


# ---------------------------------------------------------------------------
# Dépendances FastAPI
# ---------------------------------------------------------------------------
def get_users_db():
    db = UsersSession()
    try:
        yield db
    finally:
        db.close()


def get_history_db():
    db = HistorySession()
    try:
        yield db
    finally:
        db.close()
