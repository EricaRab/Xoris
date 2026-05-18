
from __future__ import annotations

import json
import os
import re
from typing import Optional

import httpx


                                                                            
          
                                                                            
                                                                      
OLLAMA_HOST  = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "300"))  # 5 min — llama3.2 on CPU can be slow


                                                                            
                                          
                                                                            
                  
                                                                      
                                   
                                                             
 
                                              

SYSTEM_PROMPT = """You are an expert recruitment AI assistant. Your job is to analyze how well a candidate's CV matches a Job Description (JD). You MUST respond ONLY with a valid JSON object in EXACTLY this structure (no extra commentary, no markdown, no code blocks):

{
  "scores": {
    "skills_match": <integer 0-100>,
    "experience_match": <integer 0-100>,
    "education_match": <integer 0-100>,
    "keyword_match": <integer 0-100>
  },
  "skills": {
    "matched": ["skill1", "skill2", ...],
    "partial": ["skill3", ...],
    "missing": ["skill4", ...]
  },
  "comparisons": [
    {
      "requirement": "<a key requirement from the JD>",
      "evidence": "<evidence found in the CV, or 'No clear evidence found'>",
      "status": "matched" | "partial" | "missing"
    }
    // 4 to 6 items
  ],
  "keywords": [
    {
      "keyword": "<keyword>",
      "found": "Yes" | "No" | "Partial",
      "relevance": "High" | "Medium" | "Low",
      "notes": "<short note>"
    }
    // 6 to 10 items, the most important keywords from the JD
  ],
  "suggestions": [
    {
      "title": "<short actionable title>",
      "priority": "High" | "Medium" | "Low",
      "description": "<concrete suggestion to improve the CV>"
    }
    // 3 to 5 items
  ],
  "recommendation_summary": "<2-3 sentences explaining the overall fit>",
  "recommendation_bullets": [
    "<bullet 1>",
    "<bullet 2>",
    "<bullet 3>"
  ]
}

Rules:
- Be honest and concrete: cite specific evidence from the CV when possible.
- Skills listed must actually appear (literally or by clear synonym) in the JD.
- "matched" = clear evidence in CV; "partial" = some evidence but incomplete; "missing" = no evidence.
- Suggestions must be actionable (e.g. "Add AWS deployment experience" not "Improve your CV").
- Use the same language as the JD (English/French) for the response text.
"""

USER_PROMPT_TEMPLATE = """Analyze this candidate match.

===== JOB DESCRIPTION =====
{jd_text}

===== CANDIDATE CV =====
{cv_text}

Respond with the JSON object as specified."""


                                                                            
                       
                                                                            
def analyze_with_llm(cv_text: str, jd_text: str) -> dict:
                                                   
    cv_truncated = cv_text[:3000]
    jd_truncated = jd_text[:1500]

    user_msg = USER_PROMPT_TEMPLATE.format(
        jd_text=jd_truncated,
        cv_text=cv_truncated,
    )

                                   
    url = f"{OLLAMA_HOST}/api/chat"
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
            "num_predict": 300,
        },
    }

    try:
        with httpx.Client(timeout=OLLAMA_TIMEOUT) as client:
            response = client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as e:
        raise LLMUnavailableError(
            f"Ollama request timed out after {OLLAMA_TIMEOUT}s. "
            f"Try increasing OLLAMA_TIMEOUT or using a smaller model."
        ) from e
    except httpx.ConnectError as e:
        raise LLMUnavailableError(
            f"Cannot connect to Ollama at {OLLAMA_HOST}. "
            f"Make sure Ollama is running (`ollama serve`)."
        ) from e
    except httpx.HTTPStatusError as e:
        raise LLMUnavailableError(f"Ollama HTTP error {e.response.status_code}: {e}") from e
    except httpx.HTTPError as e:
        raise LLMUnavailableError(f"Ollama HTTP error: {e}") from e
    except Exception as e:
        raise LLMUnavailableError(f"Unexpected error calling Ollama: {e}") from e

                                                                   
    content = data.get("message", {}).get("content", "")
    if not content:
        raise LLMParseError("Ollama returned empty content.")

                
    try:
        return _parse_json_response(content)
    except (json.JSONDecodeError, ValueError) as e:
        raise LLMParseError(f"Failed to parse LLM response as JSON: {e}\n"
                            f"Raw response: {content[:500]}") from e


                                                                            
         
                                                                            
def _parse_json_response(content: str) -> dict:
                            
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

                                                         
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    if fence_match:
        return json.loads(fence_match.group(1))

                                                              
    obj_match = re.search(r"\{.*\}", content, re.DOTALL)
    if obj_match:
        return json.loads(obj_match.group(0))

    raise ValueError("No JSON object found in response.")


def check_ollama_available() -> tuple[bool, str]:
    try:
        with httpx.Client(timeout=5.0) as client:
            r = client.get(f"{OLLAMA_HOST}/api/tags")
            r.raise_for_status()
            tags = r.json().get("models", [])
            model_names = [m.get("name", "") for m in tags]

                                                                                   
            base_model = OLLAMA_MODEL.split(":")[0]
            installed = any(base_model in name for name in model_names)

            if installed:
                return True, f"Ollama OK with model '{OLLAMA_MODEL}'"
            else:
                return False, (
                    f"Ollama is running but model '{OLLAMA_MODEL}' is not installed.\n"
                    f"Installed models: {model_names}\n"
                    f"To install: ollama pull {OLLAMA_MODEL}"
                )
    except Exception as e:
        return False, f"Ollama not reachable at {OLLAMA_HOST}: {e}"


                                                                            
                   
                                                                            
class LLMUnavailableError(Exception):
    pass

class LLMParseError(Exception):
    pass


                                                                            
                         
                                                                            
if __name__ == "__main__":
    available, msg = check_ollama_available()
    print(msg)
    if not available:
        exit(1)

                       
    from pathlib import Path
    base = Path(__file__).parent / "data"
    cv = (base / "CV3.txt").read_text()
    jd = (base / "Offre.txt").read_text()

    print(f"\nAnalyzing CV3 vs Offre (model={OLLAMA_MODEL})...")
    result = analyze_with_llm(cv, jd)
    print(json.dumps(result, indent=2, ensure_ascii=False))
