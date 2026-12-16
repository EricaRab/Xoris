"""Routes d'authentification : /api/auth/register, /api/auth/login, /api/auth/me"""
from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr
from sqlalchemy import func
from sqlalchemy.orm import Session

from auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)
from db import User, get_users_db
import config

router = APIRouter(prefix="/api/auth", tags=["auth"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


# ---------------------------------------------------------------------------
# Schémas
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    username: str
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    email: str


class UserOut(BaseModel):
    id: int
    username: str
    email: str


# ---------------------------------------------------------------------------
# Dépendance : utilisateur courant à partir du token JWT
# ---------------------------------------------------------------------------
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_users_db),
) -> User:
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Session expirée ou token invalide")
    user = db.query(User).filter(User.username == payload.get("sub")).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable ou désactivé")
    return user


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_users_db)):
    username = body.username.strip()
    email = str(body.email).strip().lower()
    if not USERNAME_RE.match(username):
        raise HTTPException(
            400,
            "Nom d'utilisateur invalide (3 à 32 caractères : lettres, chiffres, _ . -).",
        )
    if len(body.password) < 6:
        raise HTTPException(400, "Le mot de passe doit contenir au moins 6 caractères.")
    if len(body.password) > 128:
        raise HTTPException(400, "Le mot de passe est trop long (128 caractères maximum).")
    if db.query(User).filter(func.lower(User.username) == username.lower()).first():
        raise HTTPException(400, "Ce nom d'utilisateur est déjà utilisé.")
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(400, "Cette adresse e-mail est déjà enregistrée.")

    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(body.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    minutes = max(1, config.env_int("ACCESS_TOKEN_EXPIRE_MINUTES", ACCESS_TOKEN_EXPIRE_MINUTES))
    token = create_access_token(
        {"sub": user.username},
        expires_delta=timedelta(minutes=minutes),
    )
    return TokenResponse(access_token=token, username=user.username, email=user.email)


@router.post("/login", response_model=TokenResponse)
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_users_db),
):
    username = form.username.strip()
    user = (
        db.query(User)
        .filter(func.lower(User.username) == username.lower())
        .first()
    )
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(401, "Nom d'utilisateur ou mot de passe incorrect.")
    if not user.is_active:
        raise HTTPException(403, "Ce compte est désactivé.")
    minutes = max(1, config.env_int("ACCESS_TOKEN_EXPIRE_MINUTES", ACCESS_TOKEN_EXPIRE_MINUTES))
    token = create_access_token(
        {"sub": user.username},
        expires_delta=timedelta(minutes=minutes),
    )
    return TokenResponse(access_token=token, username=user.username, email=user.email)


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return UserOut(id=current_user.id, username=current_user.username, email=current_user.email)
