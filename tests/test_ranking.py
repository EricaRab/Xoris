"""Tests du classement, de l'analyse détaillée et du mode secours (sans LLM)."""
from __future__ import annotations

import asyncio

import pytest

import analysis
from analysis import detailed_analyze, quick_rank_one, rank_cvs
from llm import LLMParseError, LLMUnavailableError


# ---------------------------------------------------------------------------
# Classement (jeu de données jouet)
# ---------------------------------------------------------------------------
def test_toy_dataset_ranking_order(toy_dataset):
    result = rank_cvs(toy_dataset["cvs"], toy_dataset["jd"])
    names = [r["name"] for r in result["results"]]
    assert names == [
        "CV3_Data_Engineer.txt",
        "CV2_Backend_Python.txt",
        "CV1_Frontend_React.txt",
    ]
    scores = [r["overall_score"] for r in result["results"]]
    assert scores == sorted(scores, reverse=True)
    # Ordres de grandeur du rapport TER : ~83 / ~60 / ~44
    cv3, cv2, cv1 = scores
    assert 75 <= cv3 <= 92
    assert 50 <= cv2 <= 70
    assert 35 <= cv1 <= 52
    assert cv3 - cv2 >= 10
    assert cv2 - cv1 >= 5

    first = result["results"][0]
    assert first["rank"] == 1
    assert first["match_label"] == "Strong Match"
    assert first["recommendation_class"] == "strong"
    assert set(first["scores"]) == {
        "skills_match", "experience_match", "education_match", "keyword_match",
    }
    assert first["quick_stats"]["matched_count"] > first["quick_stats"]["missing_count"]

    stats = result["stats"]
    assert stats["total_cvs"] == 3
    assert stats["best_score"] == cv3
    assert stats["avg_score"] == int(sum(scores) / 3)
    assert stats["strong_count"] + stats["good_count"] + stats["moderate_count"] + stats["weak_count"] == 3


def test_rank_cvs_is_cached_and_deterministic(toy_dataset):
    first = rank_cvs(toy_dataset["cvs"], toy_dataset["jd"])
    second = rank_cvs(toy_dataset["cvs"], toy_dataset["jd"])
    assert [r["overall_score"] for r in first["results"]] == [r["overall_score"] for r in second["results"]]
    assert first["stats"] == second["stats"]


def test_rank_cvs_edge_cases():
    assert rank_cvs([], "offre")["results"] == []
    assert rank_cvs([{"name": "cv", "text": "texte"}], "")["results"] == []
    assert rank_cvs([{"name": "cv", "text": "   "}], "offre")["results"] == []
    # Un seul CV valide
    single = rank_cvs([{"name": "cv", "text": "Python SQL"}], "Python SQL")
    assert len(single["results"]) == 1
    assert single["results"][0]["rank"] == 1


def test_quick_rank_one():
    result = quick_rank_one("Python data engineer SQL NLP", "Python NLP SQL data engineer", cv_name="cv_test")
    assert result["overall_score"] > 40
    assert "scores" in result and "quick_stats" in result
    empty = quick_rank_one("", "offre")
    assert empty["overall_score"] == 0
    assert empty["match_label"] == "Weak Match"


# ---------------------------------------------------------------------------
# Analyse détaillée en mode règles (use_llm=False)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("cv_index,expected_score_min", [(2, 75), (1, 50), (0, 35)])
def test_detailed_analyze_rules_only(toy_dataset, cv_index, expected_score_min):
    cv = toy_dataset["cvs"][cv_index]
    result = asyncio.run(
        detailed_analyze(cv["text"], toy_dataset["jd"], cv_name=cv["name"], use_llm=False)
    )
    assert result["analysis_mode"] == "rules"
    assert result["_llm_used"] is False
    assert result["llm_used"] is False
    assert result["overall_score"] >= expected_score_min
    assert result["match_label"] in ("Strong Match", "Good Match", "Moderate Match", "Weak Match")
    assert result["recommendation_status"]
    assert result["recommendation_summary"]
    assert 1 <= len(result["recommendation_bullets"]) <= 3
    assert set(result["scores"]) == {
        "skills_match", "experience_match", "education_match", "keyword_match",
    }
    for value in result["scores"].values():
        assert 0 <= value <= 100
    assert isinstance(result["elapsed_ms"], int)


def test_detailed_analyze_skills_and_keywords(toy_dataset):
    cv3 = toy_dataset["cvs"][2]
    result = asyncio.run(
        detailed_analyze(cv3["text"], toy_dataset["jd"], cv_name=cv3["name"], use_llm=False)
    )
    skills = result["skills"]
    assert "Python" in skills["matched"]
    assert "NLP" in skills["matched"]
    assert "Data Pipeline" in skills["matched"]
    # Compétence présente dans l'offre mais pas dans le CV3
    assert "Data Processing" in skills["missing"]
    assert set(skills) == {"matched", "partial", "missing"}

    comparisons = result["comparisons"]
    assert 1 <= len(comparisons) <= 5
    for item in comparisons:
        assert item["status"] in ("matched", "partial", "missing")
        assert item["requirement"]
        assert item["evidence"]
        # Les titres de section (« Required technical skills: ») et les lignes
        # d'en-tête de l'offre (« Job Title: ... ») sont exclus
        assert not item["requirement"].endswith(":")
        assert not item["requirement"].lower().startswith("job title:")

    keywords = result["keywords"]
    assert len(keywords) > 0
    by_kw = {k["keyword"]: k for k in keywords}
    assert by_kw["Python"]["found"] == "Yes"
    assert by_kw["Data Pipeline"]["found"] == "Yes"
    assert by_kw["Python"]["relevance"] in ("High", "Medium")
    for item in keywords:
        assert item["found"] in ("Yes", "No", "Partial")
        assert item["relevance"] in ("High", "Medium", "Low")
        assert item["notes"]

    suggestions = result["suggestions"]
    assert 1 <= len(suggestions) <= 4
    for item in suggestions:
        assert item["priority"] in ("High", "Medium", "Low")
        assert item["title"] and item["description"]


def test_detailed_analyze_recommendation_levels(toy_dataset):
    strong = asyncio.run(
        detailed_analyze(toy_dataset["cvs"][2]["text"], toy_dataset["jd"], use_llm=False)
    )
    weak = asyncio.run(
        detailed_analyze(
            "Graphiste illustrateur, maîtrise de Photoshop et de la peinture numérique.",
            "Python SQL data engineer NLP embeddings FastAPI Docker Git",
            use_llm=False,
        )
    )
    assert strong["overall_score"] > weak["overall_score"]
    assert strong["recommendation_status"] == "Recommandé pour un entretien"
    assert weak["overall_score"] < 40


# ---------------------------------------------------------------------------
# Intégration LLM (mockée)
# ---------------------------------------------------------------------------
def test_detailed_analyze_merges_llm_result(toy_dataset, monkeypatch):
    import analysis as analysis_module

    async def fake_llm(cv_text, jd_text, context=None):
        return {
            "scores": {"skills_match": 88, "experience_match": "72%"},
            "recommendation_summary": "Résumé généré par le LLM.",
            "recommendation_bullets": ["Point un", "Point deux"],
            "skills": {"matched": ["Python"], "partial": [], "missing": []},
            "comparisons": [
                {"requirement": "Python", "evidence": "CV mentionne Python", "status": "matched"},
                {"requirement": "SQL", "evidence": "", "status": "partial"},
            ],
            "keywords": [
                {"keyword": "Python", "found": "yes", "relevance": "high", "notes": "OK"},
            ],
            "suggestions": [
                {"title": "Ajouter Docker", "priority": "high", "description": "Former sur Docker"},
            ],
        }

    monkeypatch.setattr(analysis_module, "analyze_with_llm_async", fake_llm)
    result = asyncio.run(
        detailed_analyze(toy_dataset["cvs"][2]["text"], toy_dataset["jd"], use_llm=True)
    )
    assert result["analysis_mode"] == "llm"
    assert result["_llm_used"] is True
    assert result["llm_message"] == ""
    assert result["scores"]["skills_match"] == 88
    assert result["scores"]["experience_match"] == 72
    assert result["recommendation_summary"] == "Résumé généré par le LLM."
    assert result["recommendation_bullets"] == ["Point un", "Point deux"]
    assert result["skills"] == {"matched": ["Python"], "partial": [], "missing": []}
    assert result["comparisons"][0]["status"] == "matched"
    assert result["comparisons"][1]["status"] == "partial"
    assert result["keywords"][0]["found"] == "Yes"
    assert result["keywords"][0]["relevance"] == "High"
    assert result["suggestions"][0]["priority"] == "High"


@pytest.mark.parametrize(
    "error",
    [LLMUnavailableError("Ollama injoignable"), LLMParseError("JSON invalide"), RuntimeError("boom")],
)
def test_detailed_analyze_falls_back_when_llm_fails(toy_dataset, monkeypatch, error):
    import analysis as analysis_module

    async def failing_llm(cv_text, jd_text, context=None):
        raise error

    monkeypatch.setattr(analysis_module, "analyze_with_llm_async", failing_llm)
    result = asyncio.run(
        detailed_analyze(toy_dataset["cvs"][2]["text"], toy_dataset["jd"], use_llm=True)
    )
    assert result["analysis_mode"] == "rules"
    assert result["_llm_used"] is False
    assert result["llm_message"]
    assert result["overall_score"] >= 75
    assert result["skills"]["matched"]
    assert result["suggestions"]


def test_merge_llm_result_tolerates_invalid_payloads():
    baseline = {
        "scores": {"skills_match": 50, "experience_match": 40, "education_match": 30, "keyword_match": 20},
        "skills": {"matched": ["Python"], "partial": [], "missing": ["Docker"]},
        "comparisons": [{"requirement": "r", "evidence": "e", "status": "missing"}],
        "keywords": [],
        "suggestions": [],
        "recommendation_summary": "Base",
        "recommendation_bullets": ["b1"],
    }
    # Payload non-dictionnaire → baseline inchangée
    assert analysis._merge_llm_result("pas un dict", baseline) == baseline
    # Scores hors bornes et champs invalides
    merged = analysis._merge_llm_result(
        {
            "scores": {"skills_match": 250, "experience_match": -10, "keyword_match": "abc"},
            "skills": {"matched": "pas une liste"},
            "comparisons": [{"requirement": ""}, {"requirement": "R1", "status": "validé"}],
            "keywords": [{"keyword": "Python", "found": "oui", "relevance": "élevée"}],
            "suggestions": [{"title": "S1", "priority": "fort"}],
            "recommendation_summary": 123,
            "recommendation_bullets": [],
        },
        baseline,
    )
    assert merged["scores"]["skills_match"] == 100
    assert merged["scores"]["experience_match"] == 0
    assert merged["scores"]["keyword_match"] == 20  # conserve la base
    assert merged["skills"] == baseline["skills"]
    assert merged["comparisons"] == [{"requirement": "R1", "evidence": "", "status": "matched"}]
    assert merged["keywords"][0]["found"] == "Yes"
    assert merged["keywords"][0]["relevance"] == "High"
    assert merged["suggestions"][0]["priority"] == "High"
    assert merged["recommendation_summary"] == "Base"
