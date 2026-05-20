"""
XORIS — ATS Matching Backend  v4.1
FastAPI server with:
  - /api/auth/*           — register, login, me
  - /api/rank-cvs         — fast multi-CV ranking (embeddings + ChromaDB cache)
  - /api/detailed-analyze — deep analysis (embeddings + async Ollama)
  - /api/analyze-and-save — deep analysis + save to history (auth required)
  - /api/history/*        — saved analyses (auth required)
  - /api/health           — service + Ollama + ChromaDB status
  - /api/vector-stats     — ChromaDB collection info
"""
from __future__ import annotations

import json
import os
import sys

# Load .env before anything else so OLLAMA_MODEL etc. are set
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from core.pdf_reader import read_pdf
from analysis import detailed_analyze, rank_cvs
import llm as llm_module
from vector_store import collection_stats

from db import init_db, get_history_db, Analysis
from db.models import User
from routers import auth_router, history_router
from routers.auth_router import get_current_user

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
app = FastAPI(
    title="XORIS — ATS Matcher",
    description="CV/JD matching: embeddings + ChromaDB + Ollama LLM",
    version="4.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(history_router)


@app.on_event("startup")
def startup_event():
    init_db()
    # Pre-init ChromaDB so first request isn't slow
    try:
        from vector_store import get_chroma_client
        get_chroma_client()
    except Exception as e:
        print(f"[server] ChromaDB init warning: {e}")
    print("[server] XORIS backend ready.")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _read_upload(upload: UploadFile) -> str:
    if upload is None:
        return ""
    raw = await upload.read()
    name = (upload.filename or "").lower()
    if name.endswith(".pdf"):
        return read_pdf(raw)
    return raw.decode("utf-8", errors="replace")


def _save_analysis(db, user_id, meta, jd_text, cv_name, result) -> int:
    row = Analysis(
        user_id=user_id,
        job_title=meta.get("job_title", ""),
        department=meta.get("department", ""),
        experience_level=meta.get("experience_level", ""),
        jd_snippet=jd_text[:300],
        cv_name=cv_name,
        overall_score=result.get("overall_score", 0),
        match_label=result.get("match_label", ""),
        result_json=json.dumps(result, ensure_ascii=False),
        llm_used=int(result.get("_llm_used", False)),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row.id


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    ok, msg = llm_module.check_ollama_available()
    try:
        vstats = collection_stats()
        chroma_ok = True
    except Exception as e:
        vstats = {}
        chroma_ok = False
    return {
        "status": "ok",
        "service": "XORIS ATS v4.1",
        "ollama_available": ok,
        "ollama_message": msg,
        "ollama_model": llm_module.OLLAMA_MODEL,
        "chromadb_ok": chroma_ok,
        "vector_store": vstats,
    }


@app.get("/api/vector-stats")
async def vector_stats():
    """Return ChromaDB collection counts — useful to show in the UI."""
    try:
        stats = collection_stats()
        return {"status": "ok", "collections": stats}
    except Exception as e:
        raise HTTPException(500, f"ChromaDB error: {e}")


# ---------------------------------------------------------------------------
# CV Ranking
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
        raise HTTPException(400, "No JD content provided.")

    cv_list = []
    for f in cv_files:
        if f and f.filename:
            text = await _read_upload(f)
            if text.strip():
                cv_list.append({"name": f.filename, "text": text})
    if not cv_list:
        raise HTTPException(400, "No CV files received.")

    result = rank_cvs(cv_list, jd_content)
    result["meta"] = {
        "job_title": job_title or "",
        "department": department or "",
        "experience_level": experience_level or "",
        "cv_count": len(cv_list),
    }
    result["_cv_texts"] = cv_list
    result["_jd_text"] = jd_content
    return result


# ---------------------------------------------------------------------------
# Detailed Analysis (public — no history save)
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
        raise HTTPException(400, "No CV content provided.")

    if jd_file and jd_file.filename:
        jd_content = await _read_upload(jd_file)
    else:
        jd_content = jd_text or ""
    if not jd_content.strip():
        raise HTTPException(400, "No JD content provided.")

    result = await detailed_analyze(cv_content, jd_content,
                                    cv_name=cv_name or "cv", use_llm=use_llm)
    result["meta"] = {
        "cv_name": cv_name,
        "job_title": job_title or "",
        "department": department or "",
        "experience_level": experience_level or "",
    }
    return result


# ---------------------------------------------------------------------------
# Analyze + Save (auth required)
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
        raise HTTPException(400, "No CV content.")

    if jd_file and jd_file.filename:
        jd_content = await _read_upload(jd_file)
    else:
        jd_content = jd_text or ""
    if not jd_content.strip():
        raise HTTPException(400, "No JD content.")

    result = await detailed_analyze(cv_content, jd_content,
                                    cv_name=cv_name or "cv", use_llm=use_llm)
    meta = {
        "cv_name": cv_name,
        "job_title": job_title or "",
        "department": department or "",
        "experience_level": experience_level or "",
    }
    result["meta"] = meta
    result["history_id"] = _save_analysis(
        db=db, user_id=current_user.id, meta=meta,
        jd_text=jd_content, cv_name=cv_name or "", result=result,
    )
    return result


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------
frontend_path = Path(__file__).parent.parent / "frontend"
if frontend_path.exists():
    # app.mount("/static", StaticFiles(directory=str(frontend_path)), name="static")
    app.mount("/", StaticFiles(directory=str(frontend_path), html=True), name="frontend")

    @app.get("/")
    async def index():
        return FileResponse(str(frontend_path / "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
