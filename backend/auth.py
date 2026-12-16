"""Utilitaires d'authentification : hashage des mots de passe et gestion des tokens JWT."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

import config

ALGORITHM = "HS256"
SECRET_KEY = config.get_secret_key()  # conservé pour compatibilité
ACCESS_TOKEN_EXPIRE_MINUTES = config.env_int("ACCESS_TOKEN_EXPIRE_MINUTES", 1440)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain: str) -> str:
    return pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except Exception:
        return False


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    minutes = max(1, config.env_int("ACCESS_TOKEN_EXPIRE_MINUTES", ACCESS_TOKEN_EXPIRE_MINUTES))
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=minutes))
    to_encode["exp"] = expire
    return jwt.encode(to_encode, config.get_secret_key(), algorithm=ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, config.get_secret_key(), algorithms=[ALGORITHM])
    except JWTError:
        return None
