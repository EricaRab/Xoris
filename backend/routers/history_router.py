"""Routes d'historique : lister, consulter, enregistrer et supprimer les analyses."""
from __future__ import annotations

import json
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db import Analysis, get_history_db
from db.models import User
from routers.auth_router import get_current_user

router = APIRouter(prefix="/api/history", tags=["history"])


# ---------------------------------------------------------------------------
# Schémas
# ---------------------------------------------------------------------------
class SaveAnalysisRequest(BaseModel):
    cv_name: str = "CV"
    job_title: str = ""
    department: str = ""
    experience_level: str = ""
    jd_text: str = ""
    cv_text: str = ""
    content_hash: str = ""
    result: Dict[str, Any]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _analysis_to_dict(a: Analysis) -> dict:
    return {
        "id": a.id,
        "job_title": a.job_title,
        "department": a.department,
        "experience_level": a.experience_level,
        "cv_name": a.cv_name,
        "overall_score": a.overall_score,
        "match_label": a.match_label,
        "llm_used": bool(a.llm_used),
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "jd_snippet": a.jd_snippet,
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.get("/", response_model=List[dict])
def get_history(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_history_db),
    current_user: User = Depends(get_current_user),
):
    """Retourne l'historique paginé de l'utilisateur connecté."""
    rows = (
        db.query(Analysis)
        .filter(Analysis.user_id == current_user.id)
        .order_by(Analysis.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [_analysis_to_dict(r) for r in rows]


@router.post("/save", status_code=201)
def save_analysis(
    body: SaveAnalysisRequest,
    db: Session = Depends(get_history_db),
    current_user: User = Depends(get_current_user),
):
    """Enregistre une analyse déjà calculée, sans relancer ni embeddings ni LLM."""
    result = body.result if isinstance(body.result, dict) else {}
    # Ne pas persister les textes bruts CV/JD éventuellement joints au résultat
    result = {k: v for k, v in result.items() if k not in ("_cv_text", "_jd_text")}
    try:
        overall = int(result.get("overall_score", 0) or 0)
    except (TypeError, ValueError):
        overall = 0
    overall = max(0, min(100, overall))
    match_label = str(result.get("match_label", "") or "")[:64]
    llm_used = bool(result.get("_llm_used", result.get("llm_used", False)))

    content_hash = (body.content_hash or "").strip()[:64]
    if not content_hash and body.cv_text.strip() and body.jd_text.strip():
        try:
            from llm import _cache_key
            content_hash = _cache_key(body.cv_text, body.jd_text)
        except Exception:
            content_hash = ""

    meta = result.get("meta") if isinstance(result.get("meta"), dict) else {}
    row = Analysis(
        user_id=current_user.id,
        job_title=(body.job_title or meta.get("job_title", "") or "")[:256],
        department=(body.department or meta.get("department", "") or "")[:128],
        experience_level=(body.experience_level or meta.get("experience_level", "") or "")[:64],
        jd_snippet=(body.jd_text or "")[:300],
        cv_name=(body.cv_name or meta.get("cv_name", "") or "CV")[:256],
        overall_score=overall,
        match_label=match_label,
        result_json=json.dumps(result, ensure_ascii=False),
        llm_used=int(llm_used),
        content_hash=content_hash,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "saved": True}


@router.get("/{analysis_id}", response_model=dict)
def get_analysis(
    analysis_id: int,
    db: Session = Depends(get_history_db),
    current_user: User = Depends(get_current_user),
):
    """Retourne une analyse enregistrée avec son résultat JSON complet (contrôle anti-IDOR)."""
    row = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == current_user.id)
        .first()
    )
    if not row:
        raise HTTPException(404, "Analyse introuvable")
    data = _analysis_to_dict(row)
    try:
        data["result"] = json.loads(row.result_json) if row.result_json else {}
    except Exception:
        data["result"] = {}
    return data


@router.delete("/{analysis_id}", status_code=204)
def delete_analysis(
    analysis_id: int,
    db: Session = Depends(get_history_db),
    current_user: User = Depends(get_current_user),
):
    row = (
        db.query(Analysis)
        .filter(Analysis.id == analysis_id, Analysis.user_id == current_user.id)
        .first()
    )
    if row:
        db.delete(row)
        db.commit()
    return Response(status_code=204)
