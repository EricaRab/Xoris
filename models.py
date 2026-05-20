"""
Two separate SQLite databases as requested:
  - users.db  → authentication (users table)
  - history.db → analysis history (analyses table)
"""
from __future__ import annotations

import os
from datetime import datetime

from sqlalchemy import (
    Column, DateTime, Float, Integer, String, Text,
    create_engine, event,
)
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# ---------------------------------------------------------------------------
# DB paths — configurable via env vars
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_DB_URL    = os.getenv("USERS_DB_URL",   f"sqlite:///{BASE_DIR}/users.db")
HISTORY_DB_URL  = os.getenv("HISTORY_DB_URL", f"sqlite:///{BASE_DIR}/history.db")


# ---------------------------------------------------------------------------
# Engines
# ---------------------------------------------------------------------------
users_engine   = create_engine(USERS_DB_URL,   connect_args={"check_same_thread": False})
history_engine = create_engine(HISTORY_DB_URL, connect_args={"check_same_thread": False})

# Enable WAL mode for better concurrent read performance on SQLite
for engine in (users_engine, history_engine):
    @event.listens_for(engine, "connect")
    def set_wal(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA journal_mode=WAL")


UsersSession   = sessionmaker(bind=users_engine,   autocommit=False, autoflush=False)
HistorySession = sessionmaker(bind=history_engine, autocommit=False, autoflush=False)


# ---------------------------------------------------------------------------
# ORM Base
# ---------------------------------------------------------------------------
class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Users DB — users.db
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id            = Column(Integer, primary_key=True, index=True)
    username      = Column(String(64), unique=True, nullable=False, index=True)
    email         = Column(String(128), unique=True, nullable=False, index=True)
    hashed_password = Column(String(256), nullable=False)
    created_at    = Column(DateTime, default=datetime.utcnow)
    is_active     = Column(Integer, default=1)   # 1 = active, 0 = disabled


# ---------------------------------------------------------------------------
# History DB — history.db
# ---------------------------------------------------------------------------
class Analysis(Base):
    __tablename__ = "analyses"

    id              = Column(Integer, primary_key=True, index=True)
    user_id         = Column(Integer, nullable=False, index=True)  # FK to users.db (logical)
    job_title       = Column(String(256), default="")
    department      = Column(String(128), default="")
    experience_level = Column(String(64), default="")
    jd_snippet      = Column(Text, default="")          # first 300 chars of JD
    cv_name         = Column(String(256), default="")
    overall_score   = Column(Integer, default=0)
    match_label     = Column(String(64), default="")
    result_json     = Column(Text, default="")           # full JSON result
    llm_used        = Column(Integer, default=0)         # 0/1 boolean
    created_at      = Column(DateTime, default=datetime.utcnow)


# ---------------------------------------------------------------------------
# Create tables
# ---------------------------------------------------------------------------
def init_db() -> None:
    """Create all tables if they don't exist yet."""
    # Users table in users.db
    User.__table__.create(bind=users_engine, checkfirst=True)
    # Analyses table in history.db
    Analysis.__table__.create(bind=history_engine, checkfirst=True)
    print("[db] Tables ready — users.db + history.db")


# ---------------------------------------------------------------------------
# Dependency helpers for FastAPI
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
