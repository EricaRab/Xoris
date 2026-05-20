"""History router: save and retrieve past analyses."""
from __future__ import annotations

import json
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from db import Analysis, get_history_db
from db.models import User
from routers.auth_router import get_current_user

router = APIRouter(prefix="/api/history", tags=["history"])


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
    """Return paginated analysis history for the authenticated user."""
    rows = (
        db.query(Analysis)
        .filter(Analysis.user_id == current_user.id)
        .order_by(Analysis.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [_analysis_to_dict(r) for r in rows]


@router.get("/{analysis_id}", response_model=dict)
def get_analysis(
    analysis_id: int,
    db: Session = Depends(get_history_db),
    current_user: User = Depends(get_current_user),
):
    """Return a single saved analysis with full result JSON."""
    row = db.query(Analysis).filter(
        Analysis.id == analysis_id,
        Analysis.user_id == current_user.id,
    ).first()
    if not row:
        from fastapi import HTTPException
        raise HTTPException(404, "Analysis not found")
    d = _analysis_to_dict(row)
    try:
        d["result"] = json.loads(row.result_json) if row.result_json else {}
    except Exception:
        d["result"] = {}
    return d


@router.delete("/{analysis_id}", status_code=204)
def delete_analysis(
    analysis_id: int,
    db: Session = Depends(get_history_db),
    current_user: User = Depends(get_current_user),
):
    row = db.query(Analysis).filter(
        Analysis.id == analysis_id,
        Analysis.user_id == current_user.id,
    ).first()
    if row:
        db.delete(row)
        db.commit()
