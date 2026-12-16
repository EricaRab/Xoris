"""Tests de l'intégration Ollama : parsing, fusion, cache et disjoncteur."""
from __future__ import annotations

import asyncio
import json

import pytest

import llm


# ---------------------------------------------------------------------------
# Parsing JSON tolérant
# ---------------------------------------------------------------------------
def test_parse_json_response_plain():
    obj = llm._parse_json_response('{"scores": {"skills_match": 80}, "ok": true}')
    assert obj["scores"]["skills_match"] == 80


def test_parse_json_response_markdown_fence():
    content = 'Voici le résultat :\n```json\n{"a": 1, "b": [2, 3]}\n```\nMerci.'
    assert llm._parse_json_response(content) == {"a": 1, "b": [2, 3]}


def test_parse_json_response_embedded_object():
    content = 'Analyse terminée. {"a": {"b": 2}} Fin du texte.'
    assert llm._parse_json_response(content) == {"a": {"b": 2}}


def test_parse_json_response_trailing_commas_and_control_chars():
    content = '{"a": [1, 2,], "b": "ok",\x07}'
    assert llm._parse_json_response(content) == {"a": [1, 2], "b": "ok"}


def test_parse_json_response_curly_quotes():
    content = "{\u201ca\u201d: 1, \u201cb\u201d: \u201ctexte\u201d}"
    assert llm._parse_json_response(content) == {"a": 1, "b": "texte"}
    with pytest.raises(ValueError):
        llm._parse_json_response("aucun json ici")
    with pytest.raises(ValueError):
        llm._parse_json_response("")
    with pytest.raises(ValueError):
        llm._parse_json_response("[1, 2, 3]")


# ---------------------------------------------------------------------------
# Clé de cache
# ---------------------------------------------------------------------------
def test_cache_key_depends_on_texts_and_model(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:latest")
    key_a = llm._cache_key("cv A", "jd A")
    key_b = llm._cache_key("cv B", "jd A")
    key_c = llm._cache_key("cv A", "jd A")
    assert key_a == key_c
    assert key_a != key_b
    assert len(key_a) == 64

    monkeypatch.setenv("OLLAMA_MODEL", "mistral:latest")
    assert llm._cache_key("cv A", "jd A") != key_a


# ---------------------------------------------------------------------------
# Cache RAM
# ---------------------------------------------------------------------------
def test_ram_cache_is_lru(monkeypatch):
    monkeypatch.setattr(llm, "MAX_CACHE_SIZE", 2)
    llm.clear_llm_cache()
    llm._ram_put("k1", {"v": 1})
    llm._ram_put("k2", {"v": 2})
    assert llm._ram_get("k1") is not None  # k1 redevient le plus récent
    llm._ram_put("k3", {"v": 3})
    assert llm._ram_get("k1") is not None
    assert llm._ram_get("k2") is None  # évincé (LRU)
    assert llm._ram_get("k3") is not None
    llm.clear_llm_cache()
    assert llm._ram_get("k1") is None


# ---------------------------------------------------------------------------
# Disponibilité / disjoncteur
# ---------------------------------------------------------------------------
def test_ollama_unavailable_with_closed_port():
    llm.reset_ollama_state()
    ok, message = llm.check_ollama_available()
    assert ok is False
    assert "Ollama inaccessible" in message
    assert llm._offline_remaining() > 0
    llm.reset_ollama_state()


def test_check_ollama_available_ok(monkeypatch):
    async def fake_tags(timeout):
        return ["llama3.2:latest", "mistral:latest"]

    monkeypatch.setattr(llm, "_fetch_tags_async", fake_tags)
    llm.reset_ollama_state()
    ok, message = asyncio.run(llm.check_ollama_available_async())
    assert ok is True
    assert "disponible" in message
    assert llm._offline_remaining() == 0


def test_check_ollama_available_model_missing(monkeypatch):
    async def fake_tags(timeout):
        return ["mistral:latest"]

    monkeypatch.setattr(llm, "_fetch_tags_async", fake_tags)
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:latest")
    llm.reset_ollama_state()
    ok, message = asyncio.run(llm.check_ollama_available_async())
    assert ok is False
    assert "ollama pull llama3.2:latest" in message
    assert llm._offline_remaining() > 0
    llm.reset_ollama_state()


def test_analyze_with_llm_raises_when_ollama_unreachable(monkeypatch):
    llm.reset_ollama_state()
    llm.clear_llm_cache()
    monkeypatch.setenv("OLLAMA_HEALTH_TIMEOUT", "0.3")

    async def fake_tags(timeout):
        raise OSError("connexion refusée")

    monkeypatch.setattr(llm, "_fetch_tags_async", fake_tags)
    with pytest.raises(llm.LLMUnavailableError) as excinfo:
        asyncio.run(llm.analyze_with_llm_async("cv unique offline", "jd unique offline"))
    assert "inaccessible" in str(excinfo.value)
    # Le disjoncteur est ouvert : l'appel suivant échoue immédiatement sans réseau
    called = {"count": 0}

    async def counting_tags(timeout):
        called["count"] += 1
        return ["llama3.2:latest"]

    monkeypatch.setattr(llm, "_fetch_tags_async", counting_tags)
    with pytest.raises(llm.LLMUnavailableError) as excinfo2:
        asyncio.run(llm.analyze_with_llm_async("cv unique offline", "jd unique offline"))
    assert "indisponible" in str(excinfo2.value)
    assert called["count"] == 0
    llm.reset_ollama_state()


# ---------------------------------------------------------------------------
# Appel Ollama (mocké) + cache RAM et DB
# ---------------------------------------------------------------------------
def test_analyze_with_llm_success_and_cache(toy_dataset, monkeypatch):
    llm.reset_ollama_state()
    llm.clear_llm_cache()
    calls = {"chat": 0}

    async def fake_preflight(timeout=None):
        llm._mark_online()
        return True, "ok"

    async def fake_chat(payload):
        calls["chat"] += 1
        return {
            "message": {
                "content": json.dumps(
                    {
                        "scores": {"skills_match": 90},
                        "recommendation_summary": "OK",
                    }
                )
            }
        }

    monkeypatch.setattr(llm, "check_ollama_available_async", fake_preflight)
    monkeypatch.setattr(llm, "_ollama_chat", fake_chat)

    cv_text = "CV pytest llm success " + toy_dataset["cvs"][2]["text"]
    jd_text = "JD pytest llm success " + toy_dataset["jd"]

    result = asyncio.run(llm.analyze_with_llm_async(cv_text, jd_text, context="signal"))
    assert result["scores"]["skills_match"] == 90
    assert calls["chat"] == 1

    # Deuxième appel : servi par le cache RAM, Ollama n'est pas rappelé
    cached = asyncio.run(llm.analyze_with_llm_async(cv_text, jd_text))
    assert cached == result
    assert calls["chat"] == 1

    # Le résultat est aussi présent dans le cache DB (history.db)
    key = llm._cache_key(cv_text, jd_text)
    llm.clear_llm_cache()
    db_value = llm._db_cache_get(key)
    assert db_value == result

    # Après vidage du cache RAM, le cache DB évite l'appel réseau
    db_hit = asyncio.run(llm.analyze_with_llm_async(cv_text, jd_text))
    assert db_hit == result
    assert calls["chat"] == 1
    llm.reset_ollama_state()


def test_analyze_with_llm_parse_error(monkeypatch):
    llm.reset_ollama_state()
    llm.clear_llm_cache()

    async def fake_preflight(timeout=None):
        llm._mark_online()
        return True, "ok"

    async def fake_chat(payload):
        return {"message": {"content": "Réponse non JSON"}}

    monkeypatch.setattr(llm, "check_ollama_available_async", fake_preflight)
    monkeypatch.setattr(llm, "_ollama_chat", fake_chat)
    with pytest.raises(llm.LLMParseError):
        asyncio.run(llm.analyze_with_llm_async("cv parse error unique", "jd parse error unique"))
    llm.reset_ollama_state()


def test_analyze_with_llm_empty_content(monkeypatch):
    llm.reset_ollama_state()
    llm.clear_llm_cache()

    async def fake_preflight(timeout=None):
        llm._mark_online()
        return True, "ok"

    async def fake_chat(payload):
        return {"message": {"content": "   "}}

    monkeypatch.setattr(llm, "check_ollama_available_async", fake_preflight)
    monkeypatch.setattr(llm, "_ollama_chat", fake_chat)
    with pytest.raises(llm.LLMParseError):
        asyncio.run(llm.analyze_with_llm_async("cv empty unique", "jd empty unique"))
    llm.reset_ollama_state()


def test_build_payload_contains_options_and_truncation(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:latest")
    payload = llm._build_payload("x" * 4000, "y" * 3000, context="signaux")
    assert payload["model"] == "llama3.2:latest"
    assert payload["format"] == "json"
    assert payload["stream"] is False
    assert payload["keep_alive"]
    assert payload["options"]["temperature"] == 0.1
    user_msg = payload["messages"][1]["content"]
    assert "x" * 3000 in user_msg
    assert "x" * 3001 not in user_msg
    assert "y" * 1500 in user_msg
    assert "y" * 1501 not in user_msg
    assert "COMPUTED SIGNALS" in user_msg
