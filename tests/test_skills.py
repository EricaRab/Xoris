"""Tests du catalogue de compétences et de l'extraction."""
from __future__ import annotations

import json

from core.skills import (
    count_skill_mentions,
    extract_keywords,
    extract_skills,
    has_skill,
    skill_names,
)


def test_catalogue_is_loaded_from_json():
    names = skill_names()
    assert len(names) >= 50
    for expected in ("Python", "SQL", "FastAPI", "NLP", "Embeddings", "ChromaDB"):
        assert expected in names


def test_extract_skills_toy_dataset(toy_dataset):
    jd_skills = extract_skills(toy_dataset["jd"])
    for skill in ("Python", "NLP", "Embeddings", "Data Pipeline", "SQL", "Git"):
        assert skill in jd_skills

    by_name = {cv["name"]: extract_skills(cv["text"]) for cv in toy_dataset["cvs"]}
    assert "Python" in by_name["CV3_Data_Engineer.txt"]
    assert "Data Pipeline" in by_name["CV3_Data_Engineer.txt"]
    assert "React" in by_name["CV1_Frontend_React.txt"]
    assert "Python" not in by_name["CV1_Frontend_React.txt"]


def test_aliases_are_recognized():
    text = "Développeur React.js avec Postgres, K8s et Sentence-Transformers"
    skills = extract_skills(text)
    assert "React" in skills
    assert "PostgreSQL" in skills
    assert "Sentence Transformers" in skills


def test_skill_boundaries_for_special_characters():
    # C++ et C# ne doivent pas matcher n'importe quel mot, et .NET doit être reconnu.
    assert has_skill("Expérience en C++ et C#", "C++")
    assert has_skill("Expérience en C++ et C#", "C#")
    assert has_skill("Développement .NET / ASP.NET", ".NET")
    assert not has_skill("Je connais le langage C", "C++")
    assert not has_skill("Pythonista", "Python")


def test_count_mentions_and_has_skill():
    text = "Python, python et encore PYTHON. Pas de Java."
    assert count_skill_mentions(text, "Python") == 3
    assert count_skill_mentions(text, "Java") == 1
    assert count_skill_mentions(text, "Docker") == 0
    assert has_skill(text, "Python")
    assert not has_skill(text, "Docker")
    assert count_skill_mentions("", "Python") == 0


def test_extract_keywords_filters_stopwords():
    jd = "We are looking for a data engineer with strong Python skills and experience with SQL and Python."
    keywords = extract_keywords(jd, top_n=5)
    lowered = [k.lower() for k in keywords]
    assert "python" in lowered
    # Les mots vides et le vocabulaire générique d'offre sont exclus
    assert "with" not in lowered
    assert "experience" not in lowered
    assert len(keywords) <= 5


def test_extract_keywords_empty_or_non_informative():
    assert extract_keywords("") == []
    assert extract_keywords("les des une pour avec", top_n=5) == []


def test_custom_skills_file(tmp_path, monkeypatch):
    custom = tmp_path / "skills.json"
    custom.write_text(
        json.dumps([{"name": "Rust", "aliases": ["rustlang"]}, {"name": "WebAssembly", "aliases": ["WASM"]}]),
        encoding="utf-8",
    )
    monkeypatch.setenv("SKILLS_FILE", str(custom))
    assert skill_names() == ["Rust", "WebAssembly"]
    assert extract_skills("Expérience avec rustlang et WASM") == ["Rust", "WebAssembly"]
    assert extract_skills("Python et Docker") == []
