from __future__ import annotations

from pathlib import Path
from typing import Optional, List

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from core.pdf_reader import read_pdf
from analysis import rank_cvs, detailed_analyze
import llm


# ---------------------------------------------------------------------------
# Application setup
# ---------------------------------------------------------------------------
app = FastAPI(
    title="HireMatch AI",
    description="CV-JD matching with embeddings and Ollama LLM",
    version="3.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
async def _read_upload(upload: UploadFile) -> str:
    """Read an uploaded file and return its plain-text content.

    PDF files are processed through the pdf_reader pipeline; all other files
    are decoded as UTF-8.
    """
    if upload is None:
        return ""
    raw = await upload.read()
    name = (upload.filename or "").lower()
    if name.endswith(".pdf"):
        return read_pdf(raw)
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Health check endpoint
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    """Return service status and Ollama availability information."""
    ollama_ok, ollama_msg = llm.check_ollama_available()
    return {
        "status": "ok",
        "service": "HireMatch AI",
        "ollama_available": ollama_ok,
        "ollama_message": ollama_msg,
        "ollama_model": llm.OLLAMA_MODEL,
    }


# ---------------------------------------------------------------------------
# CV ranking endpoint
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
    """Rank multiple CVs against a job description.

    Accepts the JD as either raw text or an uploaded file.  Returns a ranked
    list of CVs with match scores and aggregate statistics.
    """
    # Resolve JD content
    if jd_file and jd_file.filename:
        jd_content = await _read_upload(jd_file)
    else:
        jd_content = jd_text or ""
    if not jd_content.strip():
        raise HTTPException(400, "No JD content found.")

    # Resolve CV content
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
    # Attach raw texts so the frontend can request detailed analysis
    result["_cv_texts"] = cv_list
    result["_jd_text"] = jd_content
    return result


# ---------------------------------------------------------------------------
# Detailed analysis endpoint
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
    """Run a detailed analysis of a single CV against a job description.

    Uses the Ollama LLM when available; falls back to a rule-based analysis
    when Ollama is offline or returns an unparseable response.
    """
    # Resolve CV content
    if cv_file and cv_file.filename:
        cv_content = await _read_upload(cv_file)
        cv_name = cv_file.filename
    else:
        cv_content = cv_text or ""
    if not cv_content.strip():
        raise HTTPException(400, "No CV content found.")

    # Resolve JD content
    if jd_file and jd_file.filename:
        jd_content = await _read_upload(jd_file)
    else:
        jd_content = jd_text or ""
    if not jd_content.strip():
        raise HTTPException(400, "No JD content found.")

    result = detailed_analyze(cv_content, jd_content, use_llm=use_llm)
    result["meta"] = {
        "cv_name": cv_name,
        "job_title": job_title or "",
        "department": department or "",
        "experience_level": experience_level or "",
    }
    return result


# ---------------------------------------------------------------------------
# Static file serving
# ---------------------------------------------------------------------------
frontend_path = Path(__file__).parent.parent / "frontend"
if frontend_path.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_path)), name="static")

    @app.get("/")
    async def index():
        """Serve the frontend entry point."""
        return FileResponse(str(frontend_path / "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
