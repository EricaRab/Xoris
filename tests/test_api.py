"""Tests de l'API FastAPI : santé, authentification, classement, historique."""
from __future__ import annotations

from pathlib import Path

from pdf_factory import make_pdf

ROOT = Path(__file__).resolve().parents[1]
TOY = ROOT / "toy_dataset"


# ---------------------------------------------------------------------------
# Santé / frontend
# ---------------------------------------------------------------------------
def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "service" in data
    assert data["ollama_available"] is False
    assert data["ollama_message"]
    assert data["ollama_model"] == "llama3.2:latest"
    assert data["chromadb_ok"] is True
    assert "cv_chunks" in data["vector_store"]


def test_vector_stats_endpoint(client):
    response = client.get("/api/vector-stats")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "cv_chunks" in data["collections"]
    assert "jd_chunks" in data["collections"]


def test_frontend_served_with_local_assets(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "xMatch" in html
    # Aucune dépendance CDN : tout est servi localement
    assert "cdn.tailwindcss.com" not in html
    assert "unpkg.com" not in html
    assert "fonts.googleapis.com" not in html
    assert "fonts.gstatic.com" not in html
    assert 'href="tailwind.css"' in html
    assert 'src="vendor/lucide.min.js"' in html
    assert 'src="app.js"' in html

    for asset in ("tailwind.css", "styles.css", "app.js", "vendor/lucide.min.js",
                  "fonts/inter-latin.woff2", "xmatch_symbole.png"):
        asset_response = client.get(f"/{asset}")
        assert asset_response.status_code == 200, asset


def test_openapi_schema(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    for path in ("/api/health", "/api/auth/register", "/api/auth/login",
                 "/api/rank-cvs", "/api/detailed-analyze", "/api/analyze-and-save",
                 "/api/history/save", "/api/history/"):
        assert path in paths


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------
def test_register_login_me(client, register_user):
    user = register_user("alice")
    me = client.get("/api/auth/me", headers=user["headers"])
    assert me.status_code == 200
    assert me.json()["username"] == user["username"]
    assert me.json()["email"] == user["email"]

    login = client.post(
        "/api/auth/login",
        data={"username": user["username"], "password": "motdepasse123"},
    )
    assert login.status_code == 200
    body = login.json()
    assert body["token_type"] == "bearer"
    assert body["username"] == user["username"]
    assert body["access_token"]

    # Connexion insensible à la casse du nom d'utilisateur
    login_case = client.post(
        "/api/auth/login",
        data={"username": user["username"].upper(), "password": "motdepasse123"},
    )
    assert login_case.status_code == 200


def test_register_validation_errors(client, register_user):
    user = register_user("bob")
    # Doublon (nom d'utilisateur, insensible à la casse)
    duplicate = client.post(
        "/api/auth/register",
        json={"username": user["username"].upper(), "email": "autre@example.com", "password": "motdepasse123"},
    )
    assert duplicate.status_code == 400
    # Doublon e-mail
    duplicate_email = client.post(
        "/api/auth/register",
        json={"username": "bob_autre", "email": user["email"].upper(), "password": "motdepasse123"},
    )
    assert duplicate_email.status_code == 400
    # Nom d'utilisateur invalide
    bad_username = client.post(
        "/api/auth/register",
        json={"username": "a", "email": "court@example.com", "password": "motdepasse123"},
    )
    assert bad_username.status_code == 400
    # Mot de passe trop court
    short_pw = client.post(
        "/api/auth/register",
        json={"username": "charlie_test", "email": "charlie@example.com", "password": "123"},
    )
    assert short_pw.status_code == 400
    # E-mail invalide
    bad_email = client.post(
        "/api/auth/register",
        json={"username": "dora_test", "email": "pas-un-email", "password": "motdepasse123"},
    )
    assert bad_email.status_code == 422


def test_login_failure_and_missing_token(client, register_user):
    user = register_user("eve")
    bad = client.post(
        "/api/auth/login",
        data={"username": user["username"], "password": "mauvais"},
    )
    assert bad.status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer invalide"}).status_code == 401
    assert client.get("/api/history/").status_code == 401


# ---------------------------------------------------------------------------
# Classement
# ---------------------------------------------------------------------------
def test_rank_cvs_endpoint_toy_dataset(client, toy_dataset):
    files = [
        ("cv_files", (cv["name"], cv["text"].encode("utf-8"), "text/plain"))
        for cv in toy_dataset["cvs"]
    ]
    response = client.post(
        "/api/rank-cvs",
        data={
            "jd_text": toy_dataset["jd"],
            "job_title": "Data Engineer / NLP Engineer",
            "department": "R&D",
            "experience_level": "Junior",
        },
        files=files,
    )
    assert response.status_code == 200, response.text
    data = response.json()
    names = [r["name"] for r in data["results"]]
    assert names == [
        "CV3_Data_Engineer.txt",
        "CV2_Backend_Python.txt",
        "CV1_Frontend_React.txt",
    ]
    assert data["results"][0]["overall_score"] >= 75
    assert data["stats"]["total_cvs"] == 3
    assert data["meta"]["job_title"] == "Data Engineer / NLP Engineer"
    assert data["meta"]["cv_count"] == 3
    # Les textes sont renvoyés pour l'analyse détaillée ultérieure
    assert len(data["_cv_texts"]) == 3
    assert data["_jd_text"] == toy_dataset["jd"]


def test_rank_cvs_endpoint_with_pdf(client, toy_dataset):
    pdf = make_pdf(
        "Python SQL NLP data engineer\nEmbeddings FastAPI Docker Git"
    )
    response = client.post(
        "/api/rank-cvs",
        data={"jd_text": toy_dataset["jd"], "job_title": "Data", "department": "R&D", "experience_level": "Junior"},
        files=[("cv_files", ("cv.pdf", pdf, "application/pdf"))],
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["results"][0]["name"] == "cv.pdf"
    assert data["results"][0]["overall_score"] > 30


def test_rank_cvs_validation(client):
    response = client.post("/api/rank-cvs", data={"jd_text": "   "})
    assert response.status_code == 400

    response = client.post(
        "/api/rank-cvs",
        data={"jd_text": "Python developer"},
        files=[("cv_files", ("vide.txt", b"   ", "text/plain"))],
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Analyse détaillée
# ---------------------------------------------------------------------------
def test_detailed_analyze_endpoint_rules(client, toy_dataset):
    cv = toy_dataset["cvs"][2]
    response = client.post(
        "/api/detailed-analyze",
        data={
            "cv_text": cv["text"],
            "jd_text": toy_dataset["jd"],
            "cv_name": cv["name"],
            "job_title": "Data Engineer",
            "department": "R&D",
            "experience_level": "Junior",
            "use_llm": "false",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["analysis_mode"] == "rules"
    assert data["_llm_used"] is False
    assert data["overall_score"] >= 75
    assert data["meta"]["cv_name"] == cv["name"]
    assert data["meta"]["job_title"] == "Data Engineer"
    assert data["skills"]["matched"]
    assert data["_cv_text"] == cv["text"]
    assert data["_jd_text"] == toy_dataset["jd"]


def test_detailed_analyze_endpoint_fallback_without_ollama(client, toy_dataset):
    """use_llm=true sans Ollama : bascule automatique sur le mode règles."""
    cv = toy_dataset["cvs"][1]
    response = client.post(
        "/api/detailed-analyze",
        data={
            "cv_text": cv["text"],
            "jd_text": toy_dataset["jd"],
            "cv_name": cv["name"],
            "use_llm": "true",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["analysis_mode"] == "rules"
    assert data["_llm_used"] is False
    assert data["llm_message"]
    assert 50 <= data["overall_score"] <= 70


def test_detailed_analyze_endpoint_with_file_upload(client, toy_dataset):
    pdf = make_pdf("Python NLP embeddings data pipeline SQL Git Docker")
    response = client.post(
        "/api/detailed-analyze",
        data={"jd_text": toy_dataset["jd"], "job_title": "Data", "use_llm": "false"},
        files={"cv_file": ("candidat.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["meta"]["cv_name"] == "candidat.pdf"
    assert "Python" in data["skills"]["matched"]


def test_detailed_analyze_validation(client):
    response = client.post("/api/detailed-analyze", data={"cv_text": "   ", "jd_text": "offre"})
    assert response.status_code == 400
    response = client.post("/api/detailed-analyze", data={"cv_text": "cv", "jd_text": "   "})
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Analyse + sauvegarde / historique
# ---------------------------------------------------------------------------
def test_analyze_and_save_requires_auth(client, toy_dataset):
    cv = toy_dataset["cvs"][2]
    response = client.post(
        "/api/analyze-and-save",
        data={"cv_text": cv["text"], "jd_text": toy_dataset["jd"], "use_llm": "false"},
    )
    assert response.status_code == 401


def test_analyze_and_save_then_history(client, register_user, toy_dataset):
    user = register_user("frank")
    cv = toy_dataset["cvs"][2]
    response = client.post(
        "/api/analyze-and-save",
        headers=user["headers"],
        data={
            "cv_text": cv["text"],
            "jd_text": toy_dataset["jd"],
            "cv_name": cv["name"],
            "job_title": "Data Engineer",
            "department": "R&D",
            "experience_level": "Junior",
            "use_llm": "false",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    history_id = data["history_id"]
    assert isinstance(history_id, int)
    assert data["overall_score"] >= 75

    # Liste de l'historique
    listing = client.get("/api/history/", headers=user["headers"])
    assert listing.status_code == 200
    items = listing.json()
    assert any(item["id"] == history_id for item in items)
    item = next(i for i in items if i["id"] == history_id)
    assert item["job_title"] == "Data Engineer"
    assert item["cv_name"] == cv["name"]
    assert item["llm_used"] is False
    assert item["overall_score"] == data["overall_score"]
    assert item["jd_snippet"].startswith("Job Title: Data Engineer")

    # Détail : résultat complet, sans textes bruts stockés
    detail = client.get(f"/api/history/{history_id}", headers=user["headers"])
    assert detail.status_code == 200
    detail_data = detail.json()
    assert detail_data["id"] == history_id
    assert detail_data["result"]["overall_score"] == data["overall_score"]
    assert "_cv_text" not in detail_data["result"]
    assert "_jd_text" not in detail_data["result"]
    assert detail_data["result"]["skills"]["matched"]

    # L'historique est propre à chaque utilisateur
    other = register_user("grace")
    assert client.get("/api/history/", headers=other["headers"]).json() == []
    assert client.get(f"/api/history/{history_id}", headers=other["headers"]).status_code == 404


def test_history_save_stores_result_without_recalculation(client, register_user):
    """POST /api/history/save enregistre le résultat fourni tel quel (aucun recalcul)."""
    user = register_user("heidi")
    synthetic_result = {
        "name": "cv.pdf",
        "overall_score": 77,
        "match_label": "Good Match",
        "recommendation_class": "good",
        "scores": {"skills_match": 70, "experience_match": 60, "education_match": 80, "keyword_match": 75},
        "skills": {"matched": ["Python"], "partial": [], "missing": []},
        "_llm_used": True,
        "llm_used": True,
        "_cv_text": "ne doit pas être stocké",
        "_jd_text": "ne doit pas être stocké",
    }
    response = client.post(
        "/api/history/save",
        headers=user["headers"],
        json={
            "cv_name": "cv.pdf",
            "job_title": "Poste test",
            "department": "QA",
            "experience_level": "Confirmé",
            "jd_text": "Description de l'offre " + "x" * 400,
            "cv_text": "Texte du CV synthétique",
            "result": synthetic_result,
        },
    )
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved["saved"] is True
    history_id = saved["id"]

    detail = client.get(f"/api/history/{history_id}", headers=user["headers"])
    assert detail.status_code == 200
    data = detail.json()
    assert data["overall_score"] == 77
    assert data["match_label"] == "Good Match"
    assert data["llm_used"] is True
    assert data["job_title"] == "Poste test"
    assert data["jd_snippet"] == ("Description de l'offre " + "x" * 400)[:300]
    result = data["result"]
    assert result["overall_score"] == 77
    assert result["scores"]["skills_match"] == 70
    assert "_cv_text" not in result
    assert "_jd_text" not in result


def test_history_save_requires_auth(client):
    response = client.post(
        "/api/history/save",
        json={"cv_name": "cv", "result": {"overall_score": 50}},
    )
    assert response.status_code == 401


def test_history_delete_and_idor(client, register_user):
    owner = register_user("ivan")
    intruder = register_user("judy")
    saved = client.post(
        "/api/history/save",
        headers=owner["headers"],
        json={
            "cv_name": "cv.txt",
            "job_title": "Poste",
            "jd_text": "offre",
            "cv_text": "cv",
            "result": {"overall_score": 55, "match_label": "Moderate Match"},
        },
    )
    history_id = saved.json()["id"]

    # Un autre utilisateur ne peut ni lire ni supprimer l'analyse
    assert client.get(f"/api/history/{history_id}", headers=intruder["headers"]).status_code == 404
    client.delete(f"/api/history/{history_id}", headers=intruder["headers"])
    still_there = client.get(f"/api/history/{history_id}", headers=owner["headers"])
    assert still_there.status_code == 200

    # Le propriétaire peut supprimer
    delete = client.delete(f"/api/history/{history_id}", headers=owner["headers"])
    assert delete.status_code == 204
    assert client.get(f"/api/history/{history_id}", headers=owner["headers"]).status_code == 404
    assert client.delete(f"/api/history/{history_id}", headers=owner["headers"]).status_code == 204


def test_history_pagination_validation(client, register_user):
    user = register_user("karl")
    response = client.get("/api/history/?limit=0", headers=user["headers"])
    assert response.status_code == 422
    response = client.get("/api/history/?limit=500", headers=user["headers"])
    assert response.status_code == 422
    response = client.get("/api/history/?limit=5&offset=0", headers=user["headers"])
    assert response.status_code == 200
