"""
Ollama LLM integration.

KEY IMPROVEMENTS over original:
- Async HTTP (httpx.AsyncClient) → non-blocking FastAPI
- Embedding-based cache: skip LLM when same (cv, jd) pair was already analyzed
- Flexible model name matching (ignores :tag suffix for availability check)
- Graceful fallback when Ollama is absent or too slow
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Optional

import httpx

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
OLLAMA_HOST    = os.getenv("OLLAMA_HOST",    "http://localhost:11434")
OLLAMA_MODEL   = os.getenv("OLLAMA_MODEL",   "llama3.2:3b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "180"))  # seconds

# ---------------------------------------------------------------------------
# Simple in-memory LLM cache  {hash → result_dict}
# Avoids re-running Ollama for identical (cv, jd) pairs within a session.
# ---------------------------------------------------------------------------
_llm_cache: dict[str, dict] = {}
MAX_CACHE_SIZE = 200


def _cache_key(cv_text: str, jd_text: str) -> str:
    payload = (cv_text[:3000] + "|||" + jd_text[:1500]).encode()
    return hashlib.sha256(payload).hexdigest()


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
- 4-6 comparisons, 6-10 keywords, 3-5 suggestions.
- Use the same language as the JD (French or English).
"""

USER_PROMPT_TEMPLATE = """Analyze this candidate match.

===== JOB DESCRIPTION =====
{jd_text}

===== CANDIDATE CV =====
{cv_text}

Respond with the JSON object only."""


# ---------------------------------------------------------------------------
# Async LLM call
# ---------------------------------------------------------------------------
async def analyze_with_llm_async(cv_text: str, jd_text: str) -> dict:
    """Call Ollama asynchronously. Raises LLMUnavailableError / LLMParseError on failure."""
    key = _cache_key(cv_text, jd_text)
    if key in _llm_cache:
        print("[llm] Cache hit — skipping Ollama call")
        return _llm_cache[key]

    user_msg = USER_PROMPT_TEMPLATE.format(
        jd_text=jd_text[:1500],
        cv_text=cv_text[:3000],
    )
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": user_msg},
        ],
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.3,
            "num_ctx": 2048,
            "num_predict": 700,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
            response = await client.post(f"{OLLAMA_HOST}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as e:
        raise LLMUnavailableError(
            f"Ollama timed out after {OLLAMA_TIMEOUT}s. "
            f"Try: OLLAMA_TIMEOUT=300 or use a smaller model."
        ) from e
    except httpx.ConnectError as e:
        raise LLMUnavailableError(
            f"Cannot connect to Ollama at {OLLAMA_HOST}. "
            f"Run: ollama serve"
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
        # Store in cache
        if len(_llm_cache) >= MAX_CACHE_SIZE:
            _llm_cache.pop(next(iter(_llm_cache)))
        _llm_cache[key] = result
        return result
    except (json.JSONDecodeError, ValueError) as e:
        raise LLMParseError(f"Failed to parse LLM JSON: {e}\nRaw: {content[:300]}") from e


def _parse_json_response(content: str) -> dict:
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    if fence:
        return json.loads(fence.group(1))
    obj = re.search(r"\{.*\}", content, re.DOTALL)
    if obj:
        return json.loads(obj.group(0))
    raise ValueError("No JSON object found in LLM response.")


# ---------------------------------------------------------------------------
# Availability check (sync — used at startup and health endpoint)
# ---------------------------------------------------------------------------
def check_ollama_available() -> tuple[bool, str]:
    try:
        with httpx.Client(timeout=5.0) as client:
            r = client.get(f"{OLLAMA_HOST}/api/tags")
            r.raise_for_status()
            tags = r.json().get("models", [])
            model_names = [m.get("name", "") for m in tags]
            # Match ignoring :tag suffix for flexibility
            base_model = OLLAMA_MODEL.split(":")[0]
            installed = any(base_model in name for name in model_names)
            if installed:
                return True, f"Ollama OK — model '{OLLAMA_MODEL}' available"
            else:
                return False, (
                    f"Ollama running but model '{OLLAMA_MODEL}' not found.\n"
                    f"Installed: {model_names}\n"
                    f"Fix: ollama pull {OLLAMA_MODEL}"
                )
    except Exception as e:
        return False, f"Ollama not reachable at {OLLAMA_HOST}: {e}"


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------
class LLMUnavailableError(Exception):
    pass

class LLMParseError(Exception):
    pass
