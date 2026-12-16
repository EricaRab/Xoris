"""
Cœur du matching CV / offre d'emploi.

ChromaDB sert uniquement à mettre en cache les embeddings des chunks.
Le calcul de la similarité cosinus est fait par notre propre code (NumPy),
conformément aux étapes du TER.

Pipeline optimisé :
  1. un seul appel d'encodage par lot pour tous les chunks manquants
     (JD + tous les CV d'un classement) ;
  2. les embeddings des chunks et des textes complets sont réutilisés entre
     les scores globaux, les dimensions, les compétences et les exigences ;
  3. les compétences techniques sont lues dans ``backend/data/skills.json`` ;
  4. le fallback rule-based est toujours calculé (rapide) et sert de base
     solide lorsque le LLM est indisponible ou renvoie un JSON incomplet.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from starlette.concurrency import run_in_threadpool

from core import embeddings
from core.chunking import chunk_text  # noqa: F401  (réexport historique)
from core.preprocessing import clean_text
from core.skills import (
    count_skill_mentions,
    extract_skills,
    skill_names,
)
from llm import LLMParseError, LLMUnavailableError, analyze_with_llm_async
from vector_store import EmbeddedDocument, get_documents_embeddings

# Conservé pour compatibilité avec d'anciens imports / scripts
COMMON_SKILLS = skill_names()

PARTIAL_SKILL_THRESHOLD = 0.55
REQUIREMENT_MATCHED_THRESHOLD = 0.55
REQUIREMENT_PARTIAL_THRESHOLD = 0.35
KEYWORD_PARTIAL_THRESHOLD = 0.45

EXPERIENCE_KEYWORDS = (
    "experience", "worked", "developed", "expérience", "stage",
    "projet", "project", "internship",
)
EDUCATION_KEYWORDS = (
    "degree", "master", "bachelor", "université", "university",
    "formation", "diplôme", "education", "éducation",
)
REQUIREMENT_MARKERS = (
    "require", "must", "should", "year", "experience with",
    "knowledge of", "proficien", "strong", "ability to", "exigé", "requis",
)


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------
def _as_matrix(values) -> np.ndarray:
    """Convertit le résultat de ``encode`` en matrice 2D float32."""
    matrix = np.asarray(values, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    return matrix


def _encode_matrix(texts: Sequence[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    return _as_matrix(embeddings.encode(list(texts)))


def _cosine_unit(a: np.ndarray, b: np.ndarray) -> float:
    """Produit scalaire borné [-1, 1] (les embeddings sont normalisés L2)."""
    return float(np.clip(np.dot(a, b), -1.0, 1.0))


def _match_label(score: int) -> Tuple[str, str]:
    if score >= 80:
        return "Strong Match", "strong"
    if score >= 60:
        return "Good Match", "good"
    if score >= 40:
        return "Moderate Match", "moderate"
    return "Weak Match", "weak"


def _recommendation_status(overall: int) -> str:
    if overall >= 80:
        return "Recommandé pour un entretien"
    if overall >= 60:
        return "À considérer pour un entretien"
    if overall >= 40:
        return "Nécessite une révision"
    return "Non recommandé"


def _extract_skills(text: str) -> List[str]:
    return extract_skills(text)


def _order_skills_by_jd(jd_text: str, skills: List[str]) -> List[str]:
    """Trie les compétences par ordre d'apparition dans l'offre (plus lisible)."""
    lowered = jd_text.lower()
    def position(skill: str) -> int:
        pos = lowered.find(skill.lower())
        return pos if pos >= 0 else 10**9
    return sorted(skills, key=lambda s: (position(s), s.lower()))


def _overall_score_from_vectors(cv_vec: np.ndarray, jd_vec: np.ndarray) -> int:
    sim = _cosine_unit(np.asarray(cv_vec, dtype=np.float32), np.asarray(jd_vec, dtype=np.float32))
    return max(0, min(100, int(round(sim * 100))))


def _overall_score(cv_text: str, jd_text: str) -> int:
    """Score cosinus global entre le CV complet et l'offre (calcul maison)."""
    matrix = _encode_matrix([clean_text(cv_text), clean_text(jd_text)])
    if matrix.shape[0] < 2:
        return 0
    return _overall_score_from_vectors(matrix[0], matrix[1])


# ---------------------------------------------------------------------------
# Scores par dimension
# ---------------------------------------------------------------------------
def _section_score(cv_doc: EmbeddedDocument, jd_full_vec: np.ndarray, keywords: Sequence[str]) -> int:
    if len(cv_doc.chunks) == 0 or cv_doc.embeddings.size == 0:
        return 0
    lowered = [c.text.lower() for c in cv_doc.chunks]
    indices = [i for i, text in enumerate(lowered) if any(k in text for k in keywords)]
    if not indices:
        indices = list(range(len(lowered)))
    sims = cv_doc.embeddings[indices] @ jd_full_vec
    return int(round(np.clip(float(np.max(sims)), 0.0, 1.0) * 100))


def _dimension_scores_prepared(
    cv_doc: EmbeddedDocument,
    jd_full_vec: np.ndarray,
    cv_skills: Sequence[str],
    jd_skills: Sequence[str],
) -> Dict[str, int]:
    exact = int(
        100 * sum(1 for s in jd_skills if s in set(cv_skills)) / len(jd_skills)
    ) if jd_skills else 0
    return {
        "skills_match": exact,
        "experience_match": _section_score(cv_doc, jd_full_vec, EXPERIENCE_KEYWORDS),
        "education_match": _section_score(cv_doc, jd_full_vec, EDUCATION_KEYWORDS),
        "keyword_match": exact,
    }


def _dimension_scores(cv_text: str, jd_text: str) -> dict:
    """Compatibilité : calcule les 4 scores d'un couple CV/offre."""
    cv_clean, jd_clean = clean_text(cv_text), clean_text(jd_text)
    cv_doc = get_documents_embeddings([(cv_clean, "cv", "cv_chunks")])[0]
    full = _encode_matrix([cv_clean, jd_clean])
    return _dimension_scores_prepared(
        cv_doc, full[1], extract_skills(cv_clean), _order_skills_by_jd(jd_clean, extract_skills(jd_clean))
    )


# ---------------------------------------------------------------------------
# Classification des compétences
# ---------------------------------------------------------------------------
def _classify_skills_prepared(
    cv_skills: Sequence[str],
    jd_skills: Sequence[str],
    cv_doc: EmbeddedDocument,
) -> dict:
    if not jd_skills:
        return {"matched": [], "partial": [], "missing": []}

    cv_set = set(cv_skills)
    matched = [s for s in jd_skills if s in cv_set]
    unmatched = [s for s in jd_skills if s not in cv_set]
    partial: List[str] = []
    missing: List[str] = []

    if unmatched and len(cv_doc.chunks) > 0 and cv_doc.embeddings.size > 0:
        skill_matrix = _encode_matrix(unmatched)
        # similarité cosinus entre chaque compétence et chaque chunk du CV
        sims = skill_matrix @ cv_doc.embeddings.T
        best = np.max(sims, axis=1)
        for skill, sim in zip(unmatched, best):
            (partial if float(sim) >= PARTIAL_SKILL_THRESHOLD else missing).append(skill)
    else:
        missing = unmatched
    return {"matched": matched, "partial": partial, "missing": missing}


def _classify_skills(cv_text: str, jd_text: str) -> dict:
    cv_clean, jd_clean = clean_text(cv_text), clean_text(jd_text)
    cv_doc = get_documents_embeddings([(cv_clean, "classify_cv", "cv_chunks")])[0]
    return _classify_skills_prepared(
        extract_skills(cv_clean),
        _order_skills_by_jd(jd_clean, extract_skills(jd_clean)),
        cv_doc,
    )


# ---------------------------------------------------------------------------
# Comparaison exigences / mots-clés / suggestions
# ---------------------------------------------------------------------------
_METADATA_LINE_RE = re.compile(
    r"^(job\s*title|position|poste|intitul[ée]|company|entreprise|location|lieu|"
    r"department|service|d[ée]partement|contract|contrat|salary|salaire|"
    r"reports?\s*to|date|reference|r[ée]f[ée]rence)\s*:",
    re.IGNORECASE,
)


def _extract_requirements(jd_text: str) -> List[str]:
    sentences: List[str] = []
    for raw in re.split(r"(?<=[.!?])\s+|\n+", jd_text):
        s = re.sub(r"^[-*•\s]+", "", raw.strip())
        # Exclut les titres de section (« Required technical skills: ») et les
        # lignes d'en-tête de l'offre (« Job Title: ... », « Location: ... »).
        if s.endswith(":") or len(s.split()) < 4 or _METADATA_LINE_RE.match(s):
            continue
        sentences.append(s)
    reqs: List[str] = []
    for s in sentences:
        if 20 <= len(s) <= 250 and any(k in s.lower() for k in REQUIREMENT_MARKERS) and s not in reqs:
            reqs.append(s)
        if len(reqs) >= 5:
            break
    if len(reqs) < 3:
        for s in sentences:
            if 20 <= len(s) <= 250 and s not in reqs:
                reqs.append(s)
            if len(reqs) >= 5:
                break
    return reqs


def _compare_requirements_prepared(jd_text: str, cv_doc: EmbeddedDocument) -> List[dict]:
    reqs = _extract_requirements(jd_text)
    if not reqs:
        return []
    if len(cv_doc.chunks) == 0 or cv_doc.embeddings.size == 0:
        return [{"requirement": r, "evidence": "Pas de contenu CV", "status": "missing"} for r in reqs]

    req_matrix = _encode_matrix(reqs)
    sims = req_matrix @ cv_doc.embeddings.T
    best_indices = np.argmax(sims, axis=1)
    items = []
    for req, best_idx, sim_row in zip(reqs, best_indices, sims):
        score = float(sim_row[best_idx])
        evidence = cv_doc.chunks[int(best_idx)].text[:180]
        if len(evidence) >= 180:
            evidence = evidence.rsplit(" ", 1)[0] + "..."
        items.append({
            "requirement": req,
            "evidence": evidence if score >= REQUIREMENT_PARTIAL_THRESHOLD else "Pas de correspondance trouvée dans le CV",
            "status": (
                "matched" if score >= REQUIREMENT_MATCHED_THRESHOLD
                else "partial" if score >= REQUIREMENT_PARTIAL_THRESHOLD
                else "missing"
            ),
        })
    return items


def _compare_requirements(cv_text: str, jd_text: str) -> List[dict]:
    cv_clean, jd_clean = clean_text(cv_text), clean_text(jd_text)
    cv_doc = get_documents_embeddings([(cv_clean, "compare_cv", "cv_chunks")])[0]
    return _compare_requirements_prepared(jd_clean, cv_doc)


def _keyword_coverage_prepared(
    jd_text: str,
    cv_clean: str,
    cv_full_vec: np.ndarray,
    jd_full_vec: np.ndarray,
    jd_skills: Sequence[str],
    top_n: int = 8,
) -> List[dict]:
    skills = list(jd_skills)[:top_n]
    if not skills:
        return []
    skill_matrix = _encode_matrix(skills)
    rows = []
    for i, skill in enumerate(skills):
        mentions = count_skill_mentions(cv_clean, skill)
        if mentions >= 2:
            found, notes = "Yes", f"Mentionné {mentions} fois"
        elif mentions == 1:
            found, notes = "Yes", "Mentionné une fois"
        else:
            sim = _cosine_unit(skill_matrix[i], cv_full_vec)
            found, notes = (
                ("Partial", "Concepts proches trouvés")
                if sim > KEYWORD_PARTIAL_THRESHOLD
                else ("No", "Non trouvé")
            )
        # Pertinence dans l'offre : fréquence dans la JD, complétée par la
        # similarité sémantique avec l'offre complète (un mot isolé a un cosinus
        # naturellement faible face à un document entier).
        jd_mentions = count_skill_mentions(jd_text, skill)
        relevance_score = _cosine_unit(skill_matrix[i], jd_full_vec)
        if jd_mentions >= 2 or relevance_score > 0.5:
            relevance = "High"
        elif jd_mentions == 1 or relevance_score > 0.3:
            relevance = "Medium"
        else:
            relevance = "Low"
        rows.append({
            "keyword": skill,
            "found": found,
            "relevance": relevance,
            "notes": notes,
        })
    return rows


def _keyword_coverage(cv_text: str, jd_text: str, top_n: int = 8) -> List[dict]:
    cv_clean, jd_clean = clean_text(cv_text), clean_text(jd_text)
    cv_doc = get_documents_embeddings([(cv_clean, "keywords_cv", "cv_chunks")])[0]
    full = _encode_matrix([cv_clean, jd_clean])
    jd_skills = _order_skills_by_jd(jd_clean, extract_skills(jd_clean))
    return _keyword_coverage_prepared(jd_clean, cv_clean, full[0], full[1], jd_skills, top_n)


def _suggestions(skills: dict, comparisons: List[dict]) -> List[dict]:
    out = []
    for s in skills.get("missing", [])[:2]:
        out.append({
            "title": f"Ajouter {s}",
            "priority": "High",
            "description": f"Compétence clé de l'offre absente du CV. Mentionner tout travail lié à {s}.",
        })
    for s in skills.get("partial", [])[:2]:
        out.append({
            "title": f"Développer {s}",
            "priority": "Medium",
            "description": f"Donner des exemples concrets et chiffrés pour {s}.",
        })
    for c in [x for x in comparisons if x.get("status") == "missing"][:1]:
        short = c["requirement"][:60] + ("..." if len(c["requirement"]) > 60 else "")
        out.append({
            "title": f"Traiter : {short}",
            "priority": "High",
            "description": "Critère de l'offre non visible dans le CV. Ajouter des exemples pertinents.",
        })
    if len(out) < 3:
        out.append({
            "title": "Quantifier les réalisations",
            "priority": "Medium",
            "description": "Utiliser des métriques concrètes pour mettre en valeur les résultats.",
        })
    return out[:4]


def _build_baseline(
    jd_text: str,
    cv_clean: str,
    cv_doc: EmbeddedDocument,
    cv_full_vec: np.ndarray,
    jd_full_vec: np.ndarray,
    cv_skills: Sequence[str],
    jd_skills: Sequence[str],
    overall: int,
) -> dict:
    """Analyse rule-based complète (embeddings + règles), sans LLM."""
    skills = _classify_skills_prepared(cv_skills, jd_skills, cv_doc)
    dim = _dimension_scores_prepared(cv_doc, jd_full_vec, cv_skills, jd_skills)
    m, p, mi = len(skills["matched"]), len(skills["partial"]), len(skills["missing"])
    total = m + p + mi
    if total > 0:
        dim["skills_match"] = int(100 * (m + 0.5 * p) / total)
    comparisons = _compare_requirements_prepared(jd_text, cv_doc)
    keywords = _keyword_coverage_prepared(
        jd_text, cv_clean, cv_full_vec, jd_full_vec, jd_skills, top_n=8
    )
    suggs = _suggestions(skills, comparisons)

    bullets = []
    if skills["matched"]:
        bullets.append(f"Bonne correspondance sur : {', '.join(skills['matched'][:3])}")
    if skills["partial"]:
        bullets.append(f"Couverture partielle : {', '.join(skills['partial'][:3])}")
    if skills["missing"]:
        bullets.append(f"Compétences manquantes : {', '.join(skills['missing'][:3])}")
    while len(bullets) < 3:
        bullets.append("Voir les sections détaillées pour plus d'informations")

    if overall >= 80:
        summary = f"Bonne correspondance globale. {m} compétences alignées avec l'offre."
    elif overall >= 60:
        summary = f"Alignement satisfaisant. {m} compétences correspondent, {mi} écarts à combler."
    elif overall >= 40:
        summary = f"Correspondance partielle. Écarts significatifs sur {mi} critères."
    else:
        summary = "Correspondance faible. La plupart des compétences requises sont absentes."

    return {
        "scores": dim,
        "skills": skills,
        "comparisons": comparisons,
        "keywords": keywords,
        "suggestions": suggs,
        "recommendation_summary": summary,
        "recommendation_bullets": bullets[:3],
    }


def _fallback_detailed(cv_text: str, jd_text: str) -> dict:
    """Analyse détaillée sans LLM — basée uniquement sur les embeddings et les règles."""
    cv_clean, jd_clean = clean_text(cv_text), clean_text(jd_text)
    cv_doc = get_documents_embeddings([(cv_clean, "fallback_cv", "cv_chunks")])[0]
    full = _encode_matrix([cv_clean, jd_clean])
    overall = _overall_score_from_vectors(full[0], full[1])
    jd_skills = _order_skills_by_jd(jd_clean, extract_skills(jd_clean))
    return _build_baseline(
        jd_clean, cv_clean, cv_doc, full[0], full[1],
        extract_skills(cv_clean), jd_skills, overall,
    )


# ---------------------------------------------------------------------------
# Fusion LLM + rule-based
# ---------------------------------------------------------------------------
def _as_score(value, default: int) -> int:
    try:
        if isinstance(value, str):
            value = value.replace("%", "").strip()
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return default


def _as_str_list(value, max_len: int = 160) -> Optional[List[str]]:
    if not isinstance(value, list):
        return None
    out = []
    for item in value:
        if isinstance(item, str) and item.strip():
            out.append(item.strip()[:max_len])
        elif isinstance(item, (int, float)):
            out.append(str(item))
    return out


def _canonical_found(value) -> str:
    s = str(value or "").strip().lower()
    if s in ("yes", "oui", "true", "found", "trouvé", "trouve", "présent"):
        return "Yes"
    if s.startswith(("partial", "partiel")):
        return "Partial"
    return "No"


def _canonical_relevance(value) -> str:
    s = str(value or "").strip().lower()
    if s.startswith(("high", "élev", "elev", "fort")):
        return "High"
    if s.startswith(("low", "faible", "bas")):
        return "Low"
    return "Medium"


def _canonical_priority(value) -> str:
    s = str(value or "").strip().lower()
    if s.startswith(("high", "élev", "elev", "fort", "haut")):
        return "High"
    if s.startswith(("low", "faible", "bas")):
        return "Low"
    return "Medium"


def _canonical_status(value) -> str:
    s = str(value or "").strip().lower()
    if s.startswith(("match", "valid", "ok")):
        return "matched"
    if s.startswith(("partial", "partiel")):
        return "partial"
    return "missing"


def _merge_llm_result(llm_result: dict, baseline: dict) -> dict:
    """Fusionne la réponse LLM avec la base rule-based, en tolérant les champs manquants."""
    merged: dict = {
        "scores": dict(baseline["scores"]),
        "skills": {k: list(v) for k, v in baseline["skills"].items()},
        "comparisons": list(baseline["comparisons"]),
        "keywords": list(baseline["keywords"]),
        "suggestions": list(baseline["suggestions"]),
        "recommendation_summary": baseline["recommendation_summary"],
        "recommendation_bullets": list(baseline["recommendation_bullets"]),
    }
    if not isinstance(llm_result, dict):
        return merged

    llm_scores = llm_result.get("scores")
    if isinstance(llm_scores, dict):
        for key in ("skills_match", "experience_match", "education_match", "keyword_match"):
            if key in llm_scores:
                merged["scores"][key] = _as_score(llm_scores[key], baseline["scores"][key])

    llm_skills = llm_result.get("skills")
    if isinstance(llm_skills, dict):
        cleaned = {}
        has_valid = False
        for key in ("matched", "partial", "missing"):
            values = _as_str_list(llm_skills.get(key)) if key in llm_skills else None
            if values is None:
                cleaned[key] = list(baseline["skills"][key])
            else:
                cleaned[key] = values
                has_valid = True
        if has_valid and any(cleaned[k] for k in cleaned):
            merged["skills"] = cleaned

    llm_comps = llm_result.get("comparisons")
    if isinstance(llm_comps, list):
        cleaned_comps = []
        for item in llm_comps:
            if not isinstance(item, dict):
                continue
            req = str(item.get("requirement", "")).strip()
            if not req:
                continue
            cleaned_comps.append({
                "requirement": req[:400],
                "evidence": str(item.get("evidence", "")).strip()[:400],
                "status": _canonical_status(item.get("status")),
            })
        if cleaned_comps:
            merged["comparisons"] = cleaned_comps[:6]

    llm_keywords = llm_result.get("keywords")
    if isinstance(llm_keywords, list):
        cleaned_kw = []
        for item in llm_keywords:
            if not isinstance(item, dict):
                continue
            kw = str(item.get("keyword", "")).strip()
            if not kw:
                continue
            cleaned_kw.append({
                "keyword": kw[:80],
                "found": _canonical_found(item.get("found")),
                "relevance": _canonical_relevance(item.get("relevance")),
                "notes": str(item.get("notes", "")).strip()[:200],
            })
        if cleaned_kw:
            merged["keywords"] = cleaned_kw[:12]

    llm_sugs = llm_result.get("suggestions")
    if isinstance(llm_sugs, list):
        cleaned_sugs = []
        for item in llm_sugs:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            if not title:
                continue
            cleaned_sugs.append({
                "title": title[:160],
                "priority": _canonical_priority(item.get("priority")),
                "description": str(item.get("description", "")).strip()[:500],
            })
        if cleaned_sugs:
            merged["suggestions"] = cleaned_sugs[:6]

    summary = llm_result.get("recommendation_summary")
    if isinstance(summary, str) and summary.strip():
        merged["recommendation_summary"] = summary.strip()[:1200]

    bullets = _as_str_list(llm_result.get("recommendation_bullets"), max_len=300)
    if bullets:
        merged["recommendation_bullets"] = bullets[:5]

    return merged


def _llm_context(baseline: dict, overall: int) -> str:
    """Résumé compact des signaux calculés, fourni au LLM pour l'ancrer."""
    skills = baseline["skills"]
    scores = baseline["scores"]
    parts = [
        f"Overall cosine score: {overall}/100",
        "Rule-based dimension scores: " + ", ".join(
            f"{k}={v}" for k, v in scores.items()
        ),
        "Matched skills: " + (", ".join(skills["matched"][:10]) or "none"),
        "Partial skills: " + (", ".join(skills["partial"][:10]) or "none"),
        "Missing skills: " + (", ".join(skills["missing"][:10]) or "none"),
    ]
    return "\n".join(parts)[:700]


# ---------------------------------------------------------------------------
# Fonctions principales
# ---------------------------------------------------------------------------
def quick_rank_one(cv_text: str, jd_text: str, cv_name: str = "cv") -> dict:
    """Classement rapide d'un seul CV (compatibilité)."""
    result = rank_cvs([{"name": cv_name, "text": cv_text}], jd_text)
    if result["results"]:
        return result["results"][0]
    return {
        "overall_score": 0,
        "match_label": "Weak Match",
        "recommendation_class": "weak",
        "scores": {
            "skills_match": 0, "experience_match": 0,
            "education_match": 0, "keyword_match": 0,
        },
        "quick_stats": {"matched_count": 0, "partial_count": 0, "missing_count": 0},
    }


def rank_cvs(cv_list: List[Dict], jd_text: str) -> dict:
    """Classe plusieurs CV par score cosinus décroissant avec l'offre.

    Les embeddings manquants (JD + tous les CV) sont encodés en un seul batch.
    """
    if not jd_text or not jd_text.strip() or not cv_list:
        return {"results": [], "stats": {"total_cvs": 0}}

    jd_clean = clean_text(jd_text)
    valid_cvs: List[Tuple[str, str]] = []
    for cv in cv_list:
        text = (cv or {}).get("text", "") or ""
        if text.strip():
            valid_cvs.append((cv.get("name") or "CV", clean_text(text)))
    if not valid_cvs:
        return {"results": [], "stats": {"total_cvs": 0}}

    # Un seul lot de documents : JD + tous les CV
    items = [(jd_clean, "jd", "jd_chunks")] + [
        (cv_clean, name, "cv_chunks") for name, cv_clean in valid_cvs
    ]
    docs = get_documents_embeddings(items)
    jd_doc, cv_docs = docs[0], docs[1:]

    # Un seul appel d'encodage pour les textes complets (JD + CV)
    full_matrix = _encode_matrix([jd_clean] + [clean for _, clean in valid_cvs])
    jd_full_vec = full_matrix[0]

    jd_skills = _order_skills_by_jd(jd_clean, extract_skills(jd_clean))

    analyses = []
    for i, (name, cv_clean) in enumerate(valid_cvs):
        cv_vec = full_matrix[i + 1]
        overall = _overall_score_from_vectors(cv_vec, jd_full_vec)
        label, cls = _match_label(overall)
        cv_skills = extract_skills(cv_clean)
        dim = _dimension_scores_prepared(cv_docs[i], jd_full_vec, cv_skills, jd_skills)
        cv_set = set(cv_skills)
        matched = [s for s in jd_skills if s in cv_set]
        missing = [s for s in jd_skills if s not in cv_set]
        analyses.append({
            "name": name,
            "overall_score": overall,
            "match_label": label,
            "recommendation_class": cls,
            "scores": dim,
            "quick_stats": {
                "matched_count": len(matched),
                "partial_count": 0,
                "missing_count": len(missing),
            },
        })

    analyses.sort(key=lambda x: (-x["overall_score"], x["name"].lower()))
    for rank, analysis in enumerate(analyses, 1):
        analysis["rank"] = rank

    scores = [a["overall_score"] for a in analyses]
    return {
        "results": analyses,
        "stats": {
            "total_cvs": len(analyses),
            "best_score": max(scores) if scores else 0,
            "avg_score": int(sum(scores) / len(scores)) if scores else 0,
            "strong_count": sum(1 for s in scores if s >= 80),
            "good_count": sum(1 for s in scores if 60 <= s < 80),
            "moderate_count": sum(1 for s in scores if 40 <= s < 60),
            "weak_count": sum(1 for s in scores if s < 40),
        },
    }


@dataclass
class _PreparedAnalysis:
    overall: int
    baseline: dict
    cv_clean: str
    jd_clean: str


def _prepare_analysis(cv_text: str, jd_text: str, cv_name: str) -> _PreparedAnalysis:
    """Partie CPU (embeddings, ChromaDB, règles) exécutée hors event loop."""
    cv_clean, jd_clean = clean_text(cv_text), clean_text(jd_text)
    cv_doc, _jd_doc = get_documents_embeddings([
        (cv_clean, cv_name, "cv_chunks"),
        (jd_clean, "jd_detailed", "jd_chunks"),
    ])
    full = _encode_matrix([cv_clean, jd_clean])
    cv_vec, jd_vec = full[0], full[1]
    overall = _overall_score_from_vectors(cv_vec, jd_vec)
    cv_skills = extract_skills(cv_clean)
    jd_skills = _order_skills_by_jd(jd_clean, extract_skills(jd_clean))
    baseline = _build_baseline(
        jd_clean, cv_clean, cv_doc, cv_vec, jd_vec, cv_skills, jd_skills, overall
    )
    return _PreparedAnalysis(overall=overall, baseline=baseline, cv_clean=cv_clean, jd_clean=jd_clean)


async def detailed_analyze(
    cv_text: str,
    jd_text: str,
    cv_name: str = "cv",
    use_llm: bool = True,
) -> dict:
    """
    Analyse complète d'un CV par rapport à une offre.

    1. Embeddings des chunks (cache ChromaDB + mémoire) et scores rule-based,
       exécutés dans un thread pour ne pas bloquer la boucle asyncio.
    2. Appel asynchrone à Ollama si disponible (avec pré-vérification rapide,
       cache RAM/DB et disjoncteur en cas de panne).
    3. Fusion tolérante de la réponse LLM avec l'analyse rule-based, ou
       fallback rule-based complet si le LLM échoue.
    """
    start = time.perf_counter()
    prep = await run_in_threadpool(_prepare_analysis, cv_text, jd_text, cv_name)
    baseline = prep.baseline
    overall = prep.overall

    merged = baseline
    llm_used = False
    llm_message = ""
    if use_llm:
        context = _llm_context(baseline, overall)
        try:
            llm_result = await analyze_with_llm_async(cv_text, jd_text, context=context)
            merged = _merge_llm_result(llm_result, baseline)
            llm_used = True
        except (LLMUnavailableError, LLMParseError) as exc:
            llm_message = str(exc)
            print(f"[analysis] LLM non disponible, fallback : {exc}")
        except Exception as exc:  # pragma: no cover - garde-fou
            llm_message = f"Erreur LLM inattendue : {type(exc).__name__}: {exc}"
            print(f"[analysis] {llm_message}")

    label, cls = _match_label(overall)
    return {
        "overall_score": overall,
        "match_label": label,
        "recommendation_status": _recommendation_status(overall),
        "recommendation_class": cls,
        "recommendation_summary": merged.get("recommendation_summary", ""),
        "recommendation_bullets": merged.get("recommendation_bullets", []),
        "scores": merged.get("scores", baseline["scores"]),
        "skills": merged.get("skills", baseline["skills"]),
        "comparisons": merged.get("comparisons", []),
        "keywords": merged.get("keywords", []),
        "suggestions": merged.get("suggestions", []),
        "_llm_used": llm_used,
        "llm_used": llm_used,
        "analysis_mode": "llm" if llm_used else "rules",
        "llm_message": llm_message,
        "elapsed_ms": int(round((time.perf_counter() - start) * 1000)),
    }
