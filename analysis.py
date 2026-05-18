
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Dict, List

import numpy as np

from core.preprocessing import clean_text
from core.chunking import chunk_text
from core.embeddings import encode, cosine

import llm as llm_module
from llm import analyze_with_llm, LLMUnavailableError, LLMParseError


                                                                            
                                                              
                                                                            
COMMON_SKILLS = [
                           
    "Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go", "Rust",
    "Ruby", "PHP", "Swift", "Kotlin", "SQL",
              
    "React", "Vue", "Angular", "Next.js", "HTML", "CSS",
    "Tailwind", "Tailwind CSS", "Redux",
                      
    "Node.js", "Django", "Flask", "FastAPI", "Spring",
    "Docker", "Kubernetes", "AWS", "Azure", "GCP",
    "CI/CD", "Jenkins", "Git", "GitHub", "GitLab",
                    
    "Machine Learning", "Deep Learning", "NLP", "Computer Vision",
    "PyTorch", "TensorFlow", "Scikit-learn", "Pandas", "NumPy",
    "Hugging Face", "Transformers", "LLM", "Embeddings", "BERT",
    "Sentence Transformers", "RAG",
               
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "BigQuery",
                   
    "Agile", "Scrum", "TDD", "REST API", "GraphQL",
    "Microservices", "Unit Testing", "Integration Testing",
    "Team Leadership", "Mentoring",
    "Performance Optimization", "UI/UX", "Accessibility",
]


                                                                            
                                           
                                                                            
def compute_overall_score(cv_text: str, jd_text: str) -> int:
    cv_emb = encode(clean_text(cv_text))
    jd_emb = encode(clean_text(jd_text))
    score = float(cosine(cv_emb, jd_emb))
                                                          
                                                              
    return max(0, min(100, int(round(score * 100))))


def match_label_from_score(score: int) -> tuple[str, str]:
    if score >= 80: return "Strong Match", "strong"
    if score >= 60: return "Good Match", "good"
    if score >= 40: return "Moderate Match", "moderate"
    return "Weak Match", "weak"


                                                                            
                                              
                                                                            
def quick_rank_one(cv_text: str, jd_text: str) -> dict:
    overall = compute_overall_score(cv_text, jd_text)
    label, cls = match_label_from_score(overall)

                                                                     
    dim_scores = _compute_dimension_scores_fast(cv_text, jd_text)

                                                      
    skills_in_jd = _extract_skills_simple(jd_text)
    skills_in_cv = set(_extract_skills_simple(cv_text))
    matched = [s for s in skills_in_jd if s in skills_in_cv]
    missing = [s for s in skills_in_jd if s not in skills_in_cv]

    return {
        "overall_score": overall,
        "match_label": label,
        "recommendation_class": cls,
        "scores": dim_scores,
        "quick_stats": {
            "matched_count": len(matched),
            "partial_count": 0,                                       
            "missing_count": len(missing),
        },
    }


def rank_cvs(cv_list: List[Dict], jd_text: str) -> dict:
    if not jd_text.strip() or not cv_list:
        return {"results": [], "stats": {"total_cvs": 0}}

    analyses = []
    for cv in cv_list:
        if not cv.get("text", "").strip():
            continue
        result = quick_rank_one(cv["text"], jd_text)
        result["name"] = cv["name"]
        analyses.append(result)

                              
    analyses.sort(key=lambda x: x["overall_score"], reverse=True)
    for i, a in enumerate(analyses, start=1):
        a["rank"] = i

    scores = [a["overall_score"] for a in analyses]
    stats = {
        "total_cvs": len(analyses),
        "best_score": max(scores) if scores else 0,
        "avg_score": int(sum(scores) / len(scores)) if scores else 0,
        "strong_count":   sum(1 for s in scores if s >= 80),
        "good_count":     sum(1 for s in scores if 60 <= s < 80),
        "moderate_count": sum(1 for s in scores if 40 <= s < 60),
        "weak_count":     sum(1 for s in scores if s < 40),
    }

    return {"results": analyses, "stats": stats}


                                                                            
                                                          
                                                                            
def detailed_analyze(cv_text: str, jd_text: str, use_llm: bool = True) -> dict:
                                                            
    overall = compute_overall_score(cv_text, jd_text)
    label, cls = match_label_from_score(overall)

                           
    if overall >= 80:    rec_status = "Recommended for Interview"
    elif overall >= 60:  rec_status = "Consider for Interview"
    elif overall >= 40:  rec_status = "Needs Further Review"
    else:                rec_status = "Not Recommended"

                                                
    llm_result = None
    llm_used = False
    if use_llm:
        try:
            llm_result = analyze_with_llm(cv_text, jd_text)
            llm_used = True
        except (LLMUnavailableError, LLMParseError) as e:
            print(f"[analysis] LLM error, using fallback: {e}")
        except Exception as e:
            print(f"[analysis] Unexpected LLM error, using fallback: {type(e).__name__}: {e}")

    if llm_result is None:
        llm_result = _fallback_detailed_analyze(cv_text, jd_text)

                         
    return {
        "overall_score": overall,
        "match_label": label,
        "recommendation_status": rec_status,
        "recommendation_class": cls,
        "recommendation_summary": llm_result.get("recommendation_summary", ""),
        "recommendation_bullets": llm_result.get("recommendation_bullets", []),
        "scores": llm_result.get("scores", _compute_dimension_scores_fast(cv_text, jd_text)),
        "skills": llm_result.get("skills", {"matched": [], "partial": [], "missing": []}),
        "comparisons": llm_result.get("comparisons", []),
        "keywords": llm_result.get("keywords", []),
        "suggestions": llm_result.get("suggestions", []),
        "_llm_used": llm_used,                             
    }


                                                                            
                                                              
                                                                            
def _fallback_detailed_analyze(cv_text: str, jd_text: str) -> dict:
                                                
    skills = _classify_skills(cv_text, jd_text)
    dim_scores = _compute_dimension_scores_fast(cv_text, jd_text)

                                                   
    m, p, mi = len(skills["matched"]), len(skills["partial"]), len(skills["missing"])
    total = m + p + mi
    if total > 0:
        dim_scores["skills_match"] = int(100 * (m + 0.5 * p) / total)

                                                        
    comparisons = _compare_requirements(cv_text, jd_text)

              
    keywords = _keyword_coverage(cv_text, jd_text)

                 
    suggestions = _generate_suggestions(skills, comparisons)

                    
    overall = compute_overall_score(cv_text, jd_text)
    bullets = []
    if skills["matched"]:
        bullets.append(f"Strong alignment in: {', '.join(skills['matched'][:3])}")
    if skills["partial"]:
        bullets.append(f"Partial coverage in: {', '.join(skills['partial'][:3])}")
    if skills["missing"]:
        bullets.append(f"Missing or weak: {', '.join(skills['missing'][:3])}")
    while len(bullets) < 3:
        bullets.append("Additional analysis available in the detailed sections")

    if overall >= 80:
        summary = f"Strong overall match. {m} matching skills aligned with the JD."
    elif overall >= 60:
        summary = f"Good alignment with the position. {m} skills match, {mi} gaps to address."
    elif overall >= 40:
        summary = f"Moderate match. Significant gaps in {mi} required areas."
    else:
        summary = f"Weak alignment. Most required skills are missing."

    return {
        "scores": dim_scores,
        "skills": skills,
        "comparisons": comparisons,
        "keywords": keywords,
        "suggestions": suggestions,
        "recommendation_summary": summary,
        "recommendation_bullets": bullets[:3],
    }


                                                                            
                             
                                                                            
def _extract_skills_simple(text: str) -> List[str]:
    if not text:
        return []
    text_lower = text.lower()
    found = []
    for skill in COMMON_SKILLS:
        pattern = r"\b" + re.escape(skill.lower()) + r"\b"
        if re.search(pattern, text_lower):
            found.append(skill)
    return list(dict.fromkeys(found))


def _classify_skills(cv_text: str, jd_text: str) -> Dict[str, List[str]]:
    skills_in_jd = _extract_skills_simple(jd_text)
    skills_in_cv = set(_extract_skills_simple(cv_text))
    if not skills_in_jd:
        return {"matched": [], "partial": [], "missing": []}

    cv_chunks = chunk_text(clean_text(cv_text))
    cv_chunk_embs = encode([c.text for c in cv_chunks]) if cv_chunks else None

    matched, partial, missing = [], [], []
    for skill in skills_in_jd:
        if skill in skills_in_cv:
            matched.append(skill)
        elif cv_chunk_embs is not None:
            skill_emb = encode(skill)
            sims = cosine(skill_emb, cv_chunk_embs)
            sims = np.atleast_1d(np.asarray(sims).flatten())
            if float(np.max(sims)) >= 0.55:
                partial.append(skill)
            else:
                missing.append(skill)
        else:
            missing.append(skill)
    return {"matched": matched, "partial": partial, "missing": missing}


def _compute_dimension_scores_fast(cv_text: str, jd_text: str) -> dict:
    cv_clean = clean_text(cv_text)
    jd_emb = encode(clean_text(jd_text))

                                  
    skills_jd = _extract_skills_simple(jd_text)
    skills_cv = set(_extract_skills_simple(cv_text))
    if skills_jd:
        skills_score = int(100 * sum(1 for s in skills_jd if s in skills_cv) / len(skills_jd))
        keyword_score = skills_score                  
    else:
        skills_score = 0
        keyword_score = 0

                                                                    
    experience_score = _section_score(cv_clean, jd_emb, [
        "experience", "experienced", "worked", "developed", "led",
        "expérience", "stage", "projet", "réalisé",
    ])
    education_score = _section_score(cv_clean, jd_emb, [
        "degree", "bachelor", "master", "phd", "university",
        "formation", "diplôme", "université", "école", "licence",
    ])

    return {
        "skills_match": skills_score,
        "experience_match": experience_score,
        "education_match": education_score,
        "keyword_match": keyword_score,
    }


def _section_score(cv_text: str, jd_emb, keywords: List[str]) -> int:
    chunks = chunk_text(cv_text)
    if not chunks:
        return 0
    relevant = [c for c in chunks if any(k in c.text.lower() for k in keywords)]
    if not relevant:
        relevant = chunks
    embs = encode([c.text for c in relevant])
    sims = cosine(jd_emb, embs)
    sims = np.atleast_1d(np.asarray(sims).flatten())
    return int(100 * float(np.max(sims)))


def _compare_requirements(cv_text: str, jd_text: str) -> List[dict]:
    requirements = _extract_requirements(jd_text, max_items=5)
    cv_chunks = chunk_text(clean_text(cv_text))
    if not cv_chunks:
        return [{"requirement": r, "evidence": "No CV content available", "status": "missing"} for r in requirements]

    chunk_embs = encode([c.text for c in cv_chunks])
    items = []
    for req in requirements:
        req_emb = encode(req)
        sims = cosine(req_emb, chunk_embs)
        sims = np.atleast_1d(np.asarray(sims).flatten())
        best_idx = int(np.argmax(sims))
        best_score = float(sims[best_idx])

        if best_score >= 0.55:
            status = "matched"
            evidence = cv_chunks[best_idx].text[:180]
        elif best_score >= 0.35:
            status = "partial"
            evidence = cv_chunks[best_idx].text[:180]
        else:
            status = "missing"
            evidence = "No clear evidence found in CV"

        if len(evidence) >= 180:
            evidence = evidence.rsplit(" ", 1)[0] + "..."

        items.append({"requirement": req, "evidence": evidence, "status": status})
    return items


def _extract_requirements(jd_text: str, max_items: int = 5) -> List[str]:
    sentences = re.split(r"(?<=[.!?])\s+|\n+", jd_text)
    kws = ["require", "must", "should", "minimum", "year", "experience with",
           "knowledge of", "proficien", "familiar", "expert", "strong",
           "ability to", "responsible for"]
    requirements = []
    for sent in sentences:
        sent = re.sub(r"^[-*•\s]+", "", sent.strip())
        if 20 <= len(sent) <= 250 and any(k in sent.lower() for k in kws):
            if sent not in requirements:
                requirements.append(sent)
        if len(requirements) >= max_items:
            break
    if len(requirements) < 3:
        for sent in sentences:
            sent = re.sub(r"^[-*•\s]+", "", sent.strip())
            if 20 <= len(sent) <= 250 and sent not in requirements:
                requirements.append(sent)
            if len(requirements) >= max_items:
                break
    return requirements[:max_items]


def _keyword_coverage(cv_text: str, jd_text: str, top_n: int = 8) -> List[dict]:
    skills_jd = _extract_skills_simple(jd_text)[:top_n]
    if not skills_jd:
        return []

    cv_lower = cv_text.lower()
    jd_emb = encode(clean_text(jd_text))
    rows = []
    for skill in skills_jd:
        pattern = r"\b" + re.escape(skill.lower()) + r"\b"
        n = len(re.findall(pattern, cv_lower))

        if n >= 2:
            found, notes = "Yes", f"Mentioned {n} times"
        elif n == 1:
            found, notes = "Yes", "Mentioned once"
        else:
            sim = float(cosine(encode(skill), encode(clean_text(cv_text))))
            if sim > 0.45:
                found, notes = "Partial", "Related concepts mentioned"
            else:
                found, notes = "No", "Not found"

        rel_sim = float(cosine(encode(skill), jd_emb))
        relevance = "High" if rel_sim > 0.5 else ("Medium" if rel_sim > 0.3 else "Low")

        rows.append({
            "keyword": skill, "found": found,
            "relevance": relevance, "notes": notes,
        })
    return rows


def _generate_suggestions(skills: dict, comparisons: List[dict]) -> List[dict]:
    suggestions = []
    for skill in skills["missing"][:2]:
        suggestions.append({
            "title": f"Add {skill} experience",
            "priority": "High",
            "description": f"This is a key missing skill from the JD. Mention any {skill}-related work or learning.",
        })
    for skill in skills["partial"][:2]:
        suggestions.append({
            "title": f"Expand on {skill}",
            "priority": "Medium",
            "description": f"Provide concrete examples and metrics for your {skill} experience.",
        })
    missing_reqs = [c for c in comparisons if c["status"] == "missing"]
    for req in missing_reqs[:1]:
        short = req["requirement"][:60] + ("..." if len(req["requirement"]) > 60 else "")
        suggestions.append({
            "title": f"Address: {short}",
            "priority": "High",
            "description": "This JD requirement is not visible in your CV. Add relevant examples.",
        })
    if len(suggestions) < 3:
        suggestions.append({
            "title": "Quantify Achievements",
            "priority": "Medium",
            "description": "Use metrics (user counts, performance gains, etc.) to make achievements stand out.",
        })
    return suggestions[:4]
