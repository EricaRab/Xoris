"""
Ollama LLM integration — with persistent DB cache.

Cache priority:
  1. RAM cache (_llm_cache)          — fastest, lost on restart
  2. DB cache  (history.db)          — persistent across restarts, Ollama never called again for same pair
  3. Ollama call                     — only when no cache hit
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Optional

import httpx
from dotenv import load_dotenv

_ENV_PATH = os.path.join(os.path.dirname(__file__), ".env")
load_dotenv(_ENV_PATH, override=True)  # override=True forces re-read every time

# ---------------------------------------------------------------------------
# Config — always read dynamically so .env is always current
# ---------------------------------------------------------------------------
def _host():    return os.getenv("OLLAMA_HOST",    "http://localhost:11434")
def _model():   return os.getenv("OLLAMA_MODEL",   "llama3.2:latest")
def _timeout(): return float(os.getenv("OLLAMA_TIMEOUT", "180"))

# These are computed AFTER load_dotenv — correct values
OLLAMA_HOST    = _host()
OLLAMA_MODEL   = _model()
OLLAMA_TIMEOUT = _timeout()

# ---------------------------------------------------------------------------
# Cache layer 1 — RAM  (lost on restart)
# ---------------------------------------------------------------------------
_llm_cache: dict[str, dict] = {}
MAX_CACHE_SIZE = 200


def _cache_key(cv_text: str, jd_text: str) -> str:
    payload = (cv_text[:3000] + "|||" + jd_text[:1500]).encode()
    return hashlib.sha256(payload).hexdigest()


# ---------------------------------------------------------------------------
# Cache layer 2 — persistent DB  (survives restarts)
# ---------------------------------------------------------------------------
def _db_cache_get(key: str) -> Optional[dict]:
    """Look up a previous LLM result in history.db by content hash."""
    try:
        from db.models import HistorySession, Analysis
        db = HistorySession()
        row = db.query(Analysis).filter(
            Analysis.content_hash == key,
            Analysis.llm_used == 1,
            Analysis.result_json != "",
        ).order_by(Analysis.created_at.desc()).first()
        db.close()
        if row and row.result_json:
            print(f"[llm] DB cache hit for hash {key[:12]}… — skipping Ollama")
            return json.loads(row.result_json)
    except Exception as e:
        print(f"[llm] DB cache lookup error (non-fatal): {e}")
    return None


def _db_cache_put(key: str, result: dict) -> None:
    """Store an LLM result in history.db as anonymous cache entry (user_id=0)."""
    try:
        from db.models import HistorySession, Analysis
        db = HistorySession()
        # Only store if not already there
        existing = db.query(Analysis).filter(Analysis.content_hash == key).first()
        if not existing:
            row = Analysis(
                user_id=0,  # anonymous cache entry
                content_hash=key,
                result_json=json.dumps(result, ensure_ascii=False),
                llm_used=1,
                cv_name="__cache__",
            )
            db.add(row)
            db.commit()
        db.close()
    except Exception as e:
        print(f"[llm] DB cache write error (non-fatal): {e}")


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """You are an expert recruitment AI. Analyze how well a CV matches a Job Description.
Respond ONLY with a valid JSON object in EXACTLY this structure (no markdown, no commentary):

{
  "scores": {
    "skills_match": <int 0-100>,
    "experience_match": <int 0-100>,
    "education_match": <int 0-100>,
    "keyword_match": <int 0-100>
  },
  "skills": {
    "matched": ["skill1", ...],
    "partial": ["skill2", ...],
    "missing": ["skill3", ...]
  },
  "comparisons": [
    {"requirement": "...", "evidence": "...", "status": "matched|partial|missing"}
  ],
  "keywords": [
    {"keyword": "...", "found": "Yes|No|Partial", "relevance": "High|Medium|Low", "notes": "..."}
  ],
  "suggestions": [
    {"title": "...", "priority": "High|Medium|Low", "description": "..."}
  ],
  "recommendation_summary": "2-3 sentences on overall fit",
  "recommendation_bullets": ["bullet 1", "bullet 2", "bullet 3"]
}

Rules:
- Be honest and cite specific CV evidence.
- 3-4 comparisons, 5-6 keywords, 3 suggestions maximum.
- Use the same language as the JD (French or English).
- Keep all string values SHORT (under 100 chars) to avoid JSON truncation.
- NEVER use double quotes inside string values, use single quotes instead.
"""

USER_PROMPT_TEMPLATE = """Analyze this candidate match.

===== JOB DESCRIPTION =====
{jd_text}

===== CANDIDATE CV =====
{cv_text}

Respond with the JSON object only."""


# ---------------------------------------------------------------------------
# Main async LLM call — with 3-layer cache
# ---------------------------------------------------------------------------
async def analyze_with_llm_async(cv_text: str, jd_text: str) -> dict:
    key = _cache_key(cv_text, jd_text)

    # Layer 1: RAM cache
    if key in _llm_cache:
        print(f"[llm] RAM cache hit — skipping Ollama")
        return _llm_cache[key]

    # Layer 2: DB cache (persistent across restarts)
    db_result = _db_cache_get(key)
    if db_result:
        _llm_cache[key] = db_result  # also warm RAM cache
        return db_result

    # Layer 3: Call Ollama
    print(f"[llm] No cache — calling Ollama ({_model()})…")
    model   = _model()
    host    = _host()
    timeout = _timeout()

    user_msg = USER_PROMPT_TEMPLATE.format(
        jd_text=jd_text[:1500],
        cv_text=cv_text[:3000],
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": user_msg},
        ],
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.1,
            "num_ctx": 4096,
            "num_predict": 1200,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(f"{host}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as e:
        raise LLMUnavailableError(
            f"Ollama timed out after {timeout}s. Try increasing OLLAMA_TIMEOUT in .env"
        ) from e
    except httpx.ConnectError as e:
        raise LLMUnavailableError(
            f"Cannot connect to Ollama at {host}. Run: ollama serve"
        ) from e
    except httpx.HTTPStatusError as e:
        raise LLMUnavailableError(f"Ollama HTTP {e.response.status_code}: {e}") from e
    except Exception as e:
        raise LLMUnavailableError(f"Unexpected Ollama error: {e}") from e

    content = data.get("message", {}).get("content", "")
    if not content:
        raise LLMParseError("Ollama returned empty content.")

    try:
        result = _parse_json_response(content)
        # Store in both caches
        if len(_llm_cache) >= MAX_CACHE_SIZE:
            _llm_cache.pop(next(iter(_llm_cache)))
        _llm_cache[key] = result
        _db_cache_put(key, result)  # persist to DB
        print(f"[llm] Result cached in RAM + DB")
        return result
    except (json.JSONDecodeError, ValueError) as e:
        raise LLMParseError(f"Failed to parse LLM JSON: {e}\nRaw: {content[:300]}") from e


def _parse_json_response(content: str) -> dict:
    # Attempt 1: direct parse
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    # Attempt 2: extract from markdown fences
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    if fence:
        try:
            return json.loads(fence.group(1))
        except json.JSONDecodeError:
            pass

    # Attempt 3: find largest {...} block
    obj = re.search(r"\{.*\}", content, re.DOTALL)
    if obj:
        try:
            return json.loads(obj.group(0))
        except json.JSONDecodeError:
            pass

    # Attempt 4: fix common LLM JSON errors and retry
    fixed = content
    # Remove trailing commas before } or ]
    fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
    # Fix unquoted keys
    fixed = re.sub(r"(\w+)\s*:", r'"\1":', fixed)
    # Remove control characters
    fixed = re.sub(r"[\x00-\x1f\x7f]", " ", fixed)
    obj2 = re.search(r"\{.*\}", fixed, re.DOTALL)
    if obj2:
        try:
            return json.loads(obj2.group(0))
        except json.JSONDecodeError:
            pass

    raise ValueError("No JSON object found in LLM response.")


# ---------------------------------------------------------------------------
# Availability check
# ---------------------------------------------------------------------------
def check_ollama_available() -> tuple[bool, str]:
    host  = _host()
    model = _model()
    try:
        with httpx.Client(timeout=5.0) as client:
            r = client.get(f"{host}/api/tags")
            r.raise_for_status()
            tags = r.json().get("models", [])
            model_names = [m.get("name", "") for m in tags]
            base_model = model.split(":")[0]
            installed = any(base_model in name for name in model_names)
            if installed:
                return True, f"Ollama OK — model '{model}' available"
            else:
                return False, (
                    f"Ollama running but model '{model}' not found.\n"
                    f"Installed: {model_names}\n"
                    f"Fix: ollama pull {model}"
                )
    except Exception as e:
        return False, f"Ollama not reachable at {host}: {e}"


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------
class LLMUnavailableError(Exception):
    pass

class LLMParseError(Exception):
    pass
