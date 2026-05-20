"""
Analysis engine: fast ranking (embeddings + ChromaDB cache) + detailed analysis (+ optional LLM).

ChromaDB is used ONLY for caching embeddings.
Cosine similarity is always computed by our own code (conformément aux étapes TER).
"""
from __future__ import annotations

import re
from typing import Dict, List

import numpy as np

from core.preprocessing import clean_text
from core.chunking import chunk_text
from core.embeddings import encode, cosine
from llm import analyze_with_llm_async, LLMUnavailableError, LLMParseError
from vector_store import get_embeddings

# ---------------------------------------------------------------------------
# Skill vocabulary
# ---------------------------------------------------------------------------
COMMON_SKILLS = [
    "Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go", "Rust",
    "Ruby", "PHP", "Swift", "Kotlin", "SQL",
    "React", "Vue", "Angular", "Next.js", "HTML", "CSS", "Tailwind", "Redux",
    "Node.js", "Django", "Flask", "FastAPI", "Spring",
    "Docker", "Kubernetes", "AWS", "Azure", "GCP", "CI/CD", "Jenkins", "Git",
    "Machine Learning", "Deep Learning", "NLP", "Computer Vision",
    "PyTorch", "TensorFlow", "Scikit-learn", "Pandas", "NumPy",
    "Hugging Face", "Transformers", "LLM", "Embeddings", "BERT",
    "Sentence Transformers", "RAG",
    "PostgreSQL", "MySQL", "MongoDB", "Redis",
    "Agile", "Scrum", "TDD", "REST API", "GraphQL",
    "Microservices", "Unit Testing", "Team Leadership",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _extract_skills(text: str) -> List[str]:
    text_lower = text.lower()
    return [s for s in COMMON_SKILLS
            if re.search(r"\b" + re.escape(s.lower()) + r"\b", text_lower)]


def _match_label(score: int) -> tuple[str, str]:
    if score >= 80: return "Strong Match", "strong"
    if score >= 60: return "Good Match", "good"
    if score >= 40: return "Moderate Match", "moderate"
    return "Weak Match", "weak"


def _overall_score(cv_text: str, jd_text: str) -> int:
    """Global cosine score between full CV and full JD (our own computation)."""
    s = float(cosine(encode(clean_text(cv_text)), encode(clean_text(jd_text))))
    return max(0, min(100, int(round(s * 100))))


def _dimension_scores(cv_text: str, jd_text: str) -> dict:
    """Compute 4 dimension scores using our own cosine on relevant chunks."""
    cv_clean = clean_text(cv_text)
    jd_emb = encode(clean_text(jd_text))

    skills_jd = _extract_skills(jd_text)
    skills_cv = set(_extract_skills(cv_text))
    skills_score = (
        int(100 * sum(1 for s in skills_jd if s in skills_cv) / len(skills_jd))
        if skills_jd else 0
    )

    def section_score(keywords):
        chunks = chunk_text(cv_clean)
        if not chunks:
            return 0
        relevant = [c for c in chunks if any(k in c.text.lower() for k in keywords)] or chunks
        sims = cosine(jd_emb, encode([c.text for c in relevant]))  # our own cosine
        return int(100 * float(np.max(np.atleast_1d(np.asarray(sims).flatten()))))

    return {
        "skills_match":     skills_score,
        "experience_match": section_score(["experience", "worked", "developed",
                                           "expérience", "stage", "projet"]),
        "education_match":  section_score(["degree", "master", "bachelor",
                                           "université", "formation", "diplôme"]),
        "keyword_match":    skills_score,
    }


def _classify_skills(cv_text: str, jd_text: str) -> dict:
    skills_jd = _extract_skills(jd_text)
    skills_cv = set(_extract_skills(cv_text))
    if not skills_jd:
        return {"matched": [], "partial": [], "missing": []}

    # Use ChromaDB-cached embeddings for CV chunks
    cv_chunks, cv_embs = get_embeddings(
        clean_text(cv_text), source_name="classify_cv", collection_name="cv_chunks"
    )

    matched, partial, missing = [], [], []
    for skill in skills_jd:
        if skill in skills_cv:
            matched.append(skill)
        elif len(cv_embs) > 0:
            # Our own cosine (not ChromaDB's internal search)
            sims = np.atleast_1d(np.asarray(cosine(encode(skill), cv_embs)).flatten())
            (partial if float(np.max(sims)) >= 0.55 else missing).append(skill)
        else:
            missing.append(skill)
    return {"matched": matched, "partial": partial, "missing": missing}


def _compare_requirements(cv_text: str, jd_text: str) -> List[dict]:
    sentences = re.split(r"(?<=[.!?])\s+|\n+", jd_text)
    kws = ["require", "must", "should", "year", "experience with",
           "knowledge of", "proficien", "strong", "ability to"]
    reqs = []
    for s in sentences:
        s = re.sub(r"^[-*•\s]+", "", s.strip())
        if 20 <= len(s) <= 250 and any(k in s.lower() for k in kws) and s not in reqs:
            reqs.append(s)
        if len(reqs) >= 5:
            break
    if len(reqs) < 3:
        for s in sentences:
            s = re.sub(r"^[-*•\s]+", "", s.strip())
            if 20 <= len(s) <= 250 and s not in reqs:
                reqs.append(s)
            if len(reqs) >= 5:
                break

    # Use ChromaDB-cached embeddings for CV chunks
    cv_chunks, chunk_embs = get_embeddings(
        clean_text(cv_text), source_name="compare_cv", collection_name="cv_chunks"
    )
    if not cv_chunks:
        return [{"requirement": r, "evidence": "No CV content", "status": "missing"} for r in reqs]

    items = []
    for req in reqs:
        # Our own cosine computation
        sims = np.atleast_1d(np.asarray(cosine(encode(req), chunk_embs)).flatten())
        best_idx = int(np.argmax(sims))
        score = float(sims[best_idx])
        evidence = cv_chunks[best_idx].text[:180]
        if len(evidence) >= 180:
            evidence = evidence.rsplit(" ", 1)[0] + "..."
        items.append({
            "requirement": req,
            "evidence": evidence if score >= 0.35 else "No clear evidence found in CV",
            "status": "matched" if score >= 0.55 else ("partial" if score >= 0.35 else "missing"),
        })
    return items


def _keyword_coverage(cv_text: str, jd_text: str, top_n: int = 8) -> List[dict]:
    skills = _extract_skills(jd_text)[:top_n]
    cv_lower = cv_text.lower()
    jd_emb = encode(clean_text(jd_text))
    rows = []
    for skill in skills:
        n = len(re.findall(r"\b" + re.escape(skill.lower()) + r"\b", cv_lower))
        if n >= 2:
            found, notes = "Yes", f"Mentioned {n} times"
        elif n == 1:
            found, notes = "Yes", "Mentioned once"
        else:
            sim = float(cosine(encode(skill), encode(clean_text(cv_text))))
            found, notes = ("Partial", "Related concepts mentioned") if sim > 0.45 else ("No", "Not found")
        rel = float(cosine(encode(skill), jd_emb))
        rows.append({
            "keyword": skill, "found": found,
            "relevance": "High" if rel > 0.5 else ("Medium" if rel > 0.3 else "Low"),
            "notes": notes,
        })
    return rows


def _suggestions(skills: dict, comparisons: List[dict]) -> List[dict]:
    out = []
    for s in skills["missing"][:2]:
        out.append({"title": f"Add {s} experience", "priority": "High",
                    "description": f"Key skill from JD missing in CV. Mention any {s}-related work."})
    for s in skills["partial"][:2]:
        out.append({"title": f"Expand on {s}", "priority": "Medium",
                    "description": f"Provide concrete examples and metrics for your {s} experience."})
    for c in [x for x in comparisons if x["status"] == "missing"][:1]:
        short = c["requirement"][:60] + ("..." if len(c["requirement"]) > 60 else "")
        out.append({"title": f"Address: {short}", "priority": "High",
                    "description": "JD requirement not visible in CV. Add relevant examples."})
    if len(out) < 3:
        out.append({"title": "Quantify Achievements", "priority": "Medium",
                    "description": "Use metrics (users, performance gains) to make achievements stand out."})
    return out[:4]


def _fallback_detailed(cv_text: str, jd_text: str) -> dict:
    skills = _classify_skills(cv_text, jd_text)
    dim = _dimension_scores(cv_text, jd_text)
    m, p, mi = len(skills["matched"]), len(skills["partial"]), len(skills["missing"])
    total = m + p + mi
    if total > 0:
        dim["skills_match"] = int(100 * (m + 0.5 * p) / total)
    comparisons = _compare_requirements(cv_text, jd_text)
    keywords = _keyword_coverage(cv_text, jd_text)
    suggs = _suggestions(skills, comparisons)
    overall = _overall_score(cv_text, jd_text)
    bullets = []
    if skills["matched"]: bullets.append(f"Strong alignment: {', '.join(skills['matched'][:3])}")
    if skills["partial"]:  bullets.append(f"Partial coverage: {', '.join(skills['partial'][:3])}")
    if skills["missing"]:  bullets.append(f"Missing skills: {', '.join(skills['missing'][:3])}")
    while len(bullets) < 3:
        bullets.append("See detailed sections for more information")
    summary = (
        f"Strong overall match. {m} skills aligned with the JD." if overall >= 80 else
        f"Good alignment. {m} skills match, {mi} gaps to address." if overall >= 60 else
        f"Moderate match. Significant gaps in {mi} required areas." if overall >= 40 else
        "Weak alignment. Most required skills are missing."
    )
    return {"scores": dim, "skills": skills, "comparisons": comparisons,
            "keywords": keywords, "suggestions": suggs,
            "recommendation_summary": summary, "recommendation_bullets": bullets[:3]}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def quick_rank_one(cv_text: str, jd_text: str, cv_name: str = "cv") -> dict:
    """
    Fast ranking for multi-CV mode.
    Uses ChromaDB to cache CV chunk embeddings.
    Cosine is computed by us.
    """
    overall = _overall_score(cv_text, jd_text)
    label, cls = _match_label(overall)
    dim = _dimension_scores(cv_text, jd_text)

    # Cache CV chunks in ChromaDB (store_document is a no-op if already cached)
    from vector_store import store_document
    store_document(clean_text(cv_text), source_name=cv_name, collection_name="cv_chunks")

    skills_jd = _extract_skills(jd_text)
    skills_cv = set(_extract_skills(cv_text))
    matched = [s for s in skills_jd if s in skills_cv]
    missing = [s for s in skills_jd if s not in skills_cv]
    return {
        "overall_score": overall,
        "match_label": label,
        "recommendation_class": cls,
        "scores": dim,
        "quick_stats": {
            "matched_count": len(matched),
            "partial_count": 0,
            "missing_count": len(missing),
        },
    }


def rank_cvs(cv_list: List[Dict], jd_text: str) -> dict:
    if not jd_text.strip() or not cv_list:
        return {"results": [], "stats": {"total_cvs": 0}}

    # Cache JD chunks in ChromaDB
    from vector_store import store_document
    store_document(clean_text(jd_text), source_name="jd", collection_name="jd_chunks")

    analyses = []
    for cv in cv_list:
        if not cv.get("text", "").strip():
            continue
        r = quick_rank_one(cv["text"], jd_text, cv_name=cv["name"])
        r["name"] = cv["name"]
        analyses.append(r)

    analyses.sort(key=lambda x: x["overall_score"], reverse=True)
    for i, a in enumerate(analyses, 1):
        a["rank"] = i

    scores = [a["overall_score"] for a in analyses]
    return {
        "results": analyses,
        "stats": {
            "total_cvs": len(analyses),
            "best_score": max(scores) if scores else 0,
            "avg_score": int(sum(scores) / len(scores)) if scores else 0,
            "strong_count":   sum(1 for s in scores if s >= 80),
            "good_count":     sum(1 for s in scores if 60 <= s < 80),
            "moderate_count": sum(1 for s in scores if 40 <= s < 60),
            "weak_count":     sum(1 for s in scores if s < 40),
        },
    }


async def detailed_analyze(cv_text: str, jd_text: str,
                            cv_name: str = "cv", use_llm: bool = True) -> dict:
    """
    Deep analysis.
    1. Cache CV + JD embeddings in ChromaDB
    2. Compute scores with our own cosine
    3. Optionally call Ollama LLM (async, non-blocking)
    4. Fallback to rule-based if Ollama unavailable
    """
    # Cache both documents in ChromaDB
    from vector_store import store_document
    store_document(clean_text(cv_text), source_name=cv_name,        collection_name="cv_chunks")
    store_document(clean_text(jd_text), source_name="jd_detailed", collection_name="jd_chunks")

    overall = _overall_score(cv_text, jd_text)
    label, cls = _match_label(overall)
    rec_status = (
        "Recommended for Interview" if overall >= 80 else
        "Consider for Interview"   if overall >= 60 else
        "Needs Further Review"     if overall >= 40 else
        "Not Recommended"
    )

    llm_result = None
    llm_used = False
    if use_llm:
        try:
            llm_result = await analyze_with_llm_async(cv_text, jd_text)
            llm_used = True
        except (LLMUnavailableError, LLMParseError) as e:
            print(f"[analysis] LLM fallback: {e}")
        except Exception as e:
            print(f"[analysis] Unexpected LLM error: {type(e).__name__}: {e}")

    if llm_result is None:
        llm_result = _fallback_detailed(cv_text, jd_text)

    return {
        "overall_score": overall,
        "match_label": label,
        "recommendation_status": rec_status,
        "recommendation_class": cls,
        "recommendation_summary": llm_result.get("recommendation_summary", ""),
        "recommendation_bullets": llm_result.get("recommendation_bullets", []),
        "scores":      llm_result.get("scores",      _dimension_scores(cv_text, jd_text)),
        "skills":      llm_result.get("skills",      {"matched": [], "partial": [], "missing": []}),
        "comparisons": llm_result.get("comparisons", []),
        "keywords":    llm_result.get("keywords",    []),
        "suggestions": llm_result.get("suggestions", []),
        "_llm_used": llm_used,
    }
