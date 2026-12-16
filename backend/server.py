"""
Serveur FastAPI principal pour XORIS (xMatch).

Routes disponibles :
  - /api/auth/*           — register, login, me
  - /api/rank-cvs         — classement rapide de plusieurs CVs
  - /api/detailed-analyze — analyse détaillée (embeddings + Ollama si dispo)
  - /api/analyze-and-save — analyse + sauvegarde dans l'historique (auth requise)
  - /api/history/*        — historique (lister, consulter, enregistrer, supprimer)
  - /api/health           — statut du serveur, Ollama et ChromaDB
  - /api/vector-stats     — infos sur les collections ChromaDB

Les traitements coûteux (lecture PDF, embeddings, ChromaDB, requêtes SQLite)
sont exécutés dans des threads via ``run_in_threadpool`` afin de ne jamais
bloquer la boucle d'événements asyncio.
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

import config
import llm as llm_module
from analysis import detailed_analyze, rank_cvs
from core.pdf_reader import read_pdf
from db import Analysis, get_history_db, init_db
from db.models import User
from routers import auth_router, history_router
from routers.auth_router import get_current_user
from vector_store import collection_stats

# La lecture du .env est centralisée dans config.py (chargé à l'import ci-dessus).
print(
    f"[config] OLLAMA_MODEL={config.env_str('OLLAMA_MODEL', config.DEFAULT_OLLAMA_MODEL)} "
    f"OLLAMA_HOST={config.env_str('OLLAMA_HOST', config.DEFAULT_OLLAMA_HOST)}"
)
if config.is_default_secret():
    print("[config] ATTENTION : SECRET_KEY par défaut utilisée — définissez-en une dans backend/.env")

MAX_UPLOAD_MB = max(1, config.env_int("MAX_UPLOAD_MB", 10))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024


def _cors_settings() -> tuple[list[str], bool]:
    """Origines autorisées via CORS_ORIGINS (séparées par des virgules).

    Par défaut, seul le serveur local est autorisé. ``*`` est accepté mais
    alors ``allow_credentials`` est désactivé (incompatible avec le navigateur).
    """
    raw = config.env_str(
        "CORS_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000",
    )
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    if not origins:
        origins = ["http://localhost:8000", "http://127.0.0.1:8000"]
    allow_credentials = "*" not in origins
    return origins, allow_credentials


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Démarrage : création des tables SQLite + initialisation ChromaDB
    try:
        await run_in_threadpool(init_db)
    except Exception as exc:  # pragma: no cover - dépend de l'environnement
        print(f"[server] Initialisation BDD impossible : {exc}")
    try:
        from vector_store import get_chroma_client

        await run_in_threadpool(get_chroma_client)
    except Exception as exc:  # pragma: no cover
        print(f"[server] ChromaDB init warning: {exc}")
    print("[server] XORIS backend prêt.")
    yield


app = FastAPI(
    title="XORIS — xMatch ATS",
    description="Matching CV/offre : embeddings Sentence-Transformers + ChromaDB + Ollama (optionnel)",
    version="4.2.0",
    lifespan=lifespan,
)

_cors_origins, _cors_credentials = _cors_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(history_router)


# ---------------------------------------------------------------------------
# Fonctions utilitaires
# ---------------------------------------------------------------------------
def _decode_upload(raw: bytes, filename: str) -> str:
    """Décode un fichier uploadé (PDF via pdfplumber/pypdf, sinon texte UTF-8)."""
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return read_pdf(raw)
    if name.endswith(".docx"):
        # Format non supporté nativement : message explicite plutôt qu'un texte binaire
        return ""
    return raw.decode("utf-8", errors="replace")


async def _read_upload(upload: UploadFile) -> str:
    """Lit un fichier uploadé hors de la boucle d'événements (taille limitée)."""
    if upload is None:
        return ""
    raw = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            413,
            f"Fichier trop volumineux (maximum {MAX_UPLOAD_MB} Mo) : {upload.filename}",
        )
    if not raw:
        return ""
    return await run_in_threadpool(_decode_upload, raw, upload.filename or "")


def _save_analysis(
    db: Session,
    user_id: int,
    meta: dict,
    jd_text: str,
    cv_name: str,
    result: dict,
    cv_text: str = "",
) -> int:
    """Enregistre une analyse dans history.db, avec hash de cache si possible."""
    content_hash = ""
    if cv_text.strip() and jd_text.strip():
        try:
            from llm import _cache_key

            content_hash = _cache_key(cv_text, jd_text)
        except Exception:
            content_hash = ""
    try:
        overall = int(result.get("overall_score", 0) or 0)
    except (TypeError, ValueError):
        overall = 0
    overall = max(0, min(100, overall))
    # Les textes bruts renvoyés au frontend ne sont pas stockés dans l'historique
    stored_result = {
        k: v for k, v in result.items() if k not in ("_cv_text", "_jd_text")
    }
    row = Analysis(
        user_id=user_id,
        job_title=str(meta.get("job_title", "") or "")[:256],
        department=str(meta.get("department", "") or "")[:128],
        experience_level=str(meta.get("experience_level", "") or "")[:64],
        jd_snippet=(jd_text or "")[:300],
        cv_name=(cv_name or "CV")[:256],
        overall_score=overall,
        match_label=str(result.get("match_label", "") or "")[:64],
        result_json=json.dumps(stored_result, ensure_ascii=False),
        llm_used=int(bool(result.get("_llm_used", result.get("llm_used", False)))),
        content_hash=content_hash,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row.id


# ---------------------------------------------------------------------------
# Santé du serveur
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    # Vérification Ollama dans un thread : ne bloque pas la boucle si Ollama rame.
    ok, msg = await run_in_threadpool(llm_module.check_ollama_available)
    try:
        vstats = await run_in_threadpool(collection_stats)
        chroma_ok = True
    except Exception:
        vstats = {}
        chroma_ok = False
    return {
        "status": "ok",
        "service": "XORIS xMatch v4.2",
        "ollama_available": ok,
        "ollama_message": msg,
        "ollama_model": config.env_str("OLLAMA_MODEL", config.DEFAULT_OLLAMA_MODEL),
        "chromadb_ok": chroma_ok,
        "vector_store": vstats,
    }


@app.get("/api/vector-stats")
async def vector_stats():
    try:
        stats = await run_in_threadpool(collection_stats)
        return {"status": "ok", "collections": stats}
    except Exception as exc:
        raise HTTPException(500, f"ChromaDB error: {exc}")


# ---------------------------------------------------------------------------
# Classement des CVs
# ---------------------------------------------------------------------------
@app.post("/api/rank-cvs")
async def rank_cvs_endpoint(
    jd_text: Optional[str] = Form(None),
    jd_file: Optional[UploadFile] = File(None),
    job_title: Optional[str] = Form(None),
    department: Optional[str] = Form(None),
    experience_level: Optional[str] = Form(None),
    cv_files: List[UploadFile] = File(default=[]),
):
    if jd_file and jd_file.filename:
        jd_content = await _read_upload(jd_file)
    else:
        jd_content = jd_text or ""
    if not jd_content.strip():
        raise HTTPException(400, "Aucune offre d'emploi fournie.")

    cv_list = []
    for f in cv_files:
        if f and f.filename:
            text = await _read_upload(f)
            if text.strip():
                cv_list.append({"name": f.filename, "text": text})
    if not cv_list:
        raise HTTPException(400, "Aucun CV reçu.")

    # Embeddings + cosinus : CPU-bound → thread
    result = await run_in_threadpool(rank_cvs, cv_list, jd_content)
    result["meta"] = {
        "job_title": job_title or "",
        "department": department or "",
        "experience_level": experience_level or "",
        "cv_count": len(cv_list),
    }
    # Textes renvoyés au frontend pour éviter un second upload lors de l'analyse
    # détaillée d'un CV du classement (le PDF n'est pas relu).
    result["_cv_texts"] = cv_list
    result["_jd_text"] = jd_content
    return result


# ---------------------------------------------------------------------------
# Analyse détaillée (sans sauvegarde)
# ---------------------------------------------------------------------------
@app.post("/api/detailed-analyze")
async def detailed_analyze_endpoint(
    cv_text: Optional[str] = Form(None),
    jd_text: Optional[str] = Form(None),
    cv_file: Optional[UploadFile] = File(None),
    jd_file: Optional[UploadFile] = File(None),
    cv_name: Optional[str] = Form("CV"),
    job_title: Optional[str] = Form(None),
    department: Optional[str] = Form(None),
    experience_level: Optional[str] = Form(None),
    use_llm: bool = Form(True),
):
    if cv_file and cv_file.filename:
        cv_content = await _read_upload(cv_file)
        cv_name = cv_file.filename
    else:
        cv_content = cv_text or ""
    if not cv_content.strip():
        raise HTTPException(400, "Aucun CV fourni.")

    if jd_file and jd_file.filename:
        jd_content = await _read_upload(jd_file)
    else:
        jd_content = jd_text or ""
    if not jd_content.strip():
        raise HTTPException(400, "Aucune offre fournie.")

    result = await detailed_analyze(
        cv_content, jd_content, cv_name=cv_name or "cv", use_llm=use_llm
    )
    result["meta"] = {
        "cv_name": cv_name,
        "job_title": job_title or "",
        "department": department or "",
        "experience_level": experience_level or "",
    }
    # Textes normalisés pour permettre l'enregistrement manuel ultérieur
    # (sans nouvel upload ni recalcul) ; jamais stockés dans history.db.
    result["_cv_text"] = cv_content
    result["_jd_text"] = jd_content
    return result


# ---------------------------------------------------------------------------
# Analyse + sauvegarde (authentification requise)
# ---------------------------------------------------------------------------
@app.post("/api/analyze-and-save")
async def analyze_and_save(
    cv_text: Optional[str] = Form(None),
    jd_text: Optional[str] = Form(None),
    cv_file: Optional[UploadFile] = File(None),
    jd_file: Optional[UploadFile] = File(None),
    cv_name: Optional[str] = Form("CV"),
    job_title: Optional[str] = Form(None),
    department: Optional[str] = Form(None),
    experience_level: Optional[str] = Form(None),
    use_llm: bool = Form(True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_history_db),
):
    if cv_file and cv_file.filename:
        cv_content = await _read_upload(cv_file)
        cv_name = cv_file.filename
    else:
        cv_content = cv_text or ""
    if not cv_content.strip():
        raise HTTPException(400, "Aucun CV fourni.")

    if jd_file and jd_file.filename:
        jd_content = await _read_upload(jd_file)
    else:
        jd_content = jd_text or ""
    if not jd_content.strip():
        raise HTTPException(400, "Aucune offre fournie.")

    result = await detailed_analyze(
        cv_content, jd_content, cv_name=cv_name or "cv", use_llm=use_llm
    )
    meta = {
        "cv_name": cv_name,
        "job_title": job_title or "",
        "department": department or "",
        "experience_level": experience_level or "",
    }
    result["meta"] = meta
    result["history_id"] = await run_in_threadpool(
        _save_analysis,
        db,
        current_user.id,
        meta,
        jd_content,
        cv_name or "",
        result,
        cv_content,  # cv_text transmis → content_hash renseigné (cache LLM DB)
    )
    result["_cv_text"] = cv_content
    result["_jd_text"] = jd_content
    return result


# ---------------------------------------------------------------------------
# Frontend statique
# ---------------------------------------------------------------------------
frontend_path = Path(__file__).parent.parent / "frontend"
if frontend_path.exists():

    @app.get("/")
    async def index():
        return FileResponse(str(frontend_path / "index.html"))

    # Monté en dernier pour ne pas intercepter les routes /api/*
    app.mount("/", StaticFiles(directory=str(frontend_path)), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
