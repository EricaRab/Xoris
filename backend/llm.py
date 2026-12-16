"""
Intégration Ollama pour l'analyse LLM.

Robustesse et performances :
  - pré-vérification rapide de ``/api/tags`` (timeout court) avant l'appel au
    modèle, avec cache positif de quelques secondes ;
  - disjoncteur (circuit breaker) : si Ollama est injoignable, en timeout ou
    renvoie une erreur, les analyses suivantes basculent immédiatement en
    fallback rule-based pendant ``OLLAMA_COOLDOWN`` secondes (30 s par défaut) ;
  - un seul retry sur erreur de connexion / HTTP 5xx (jamais sur timeout pour
    ne pas doubler l'attente) ;
  - ``keep_alive`` envoyé à Ollama pour garder le modèle chargé en mémoire ;
  - cache à 2 niveaux : RAM (LRU, FIFO historique) + base SQLite history.db ;
  - clé de cache basée sur le texte complet, le modèle et la version du prompt.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import threading
import time
from collections import OrderedDict
from typing import Optional

import httpx

import config

PROMPT_VERSION = "v2"
OLLAMA_HOST = config.env_str("OLLAMA_HOST", config.DEFAULT_OLLAMA_HOST).rstrip("/")
OLLAMA_MODEL = config.env_str("OLLAMA_MODEL", config.DEFAULT_OLLAMA_MODEL)
OLLAMA_TIMEOUT = config.env_float("OLLAMA_TIMEOUT", 90.0)

# Cache RAM (LRU)
_llm_cache: "OrderedDict[str, dict]" = OrderedDict()
MAX_CACHE_SIZE = max(1, config.env_int("LLM_CACHE_MAX", 200))

# Disjoncteur Ollama
_state_lock = threading.RLock()
_offline_until = 0.0
_offline_reason = ""
_last_ok_at = 0.0


def _host() -> str:
    return config.env_str("OLLAMA_HOST", OLLAMA_HOST).rstrip("/")


def _model() -> str:
    return config.env_str("OLLAMA_MODEL", OLLAMA_MODEL)


def _timeout() -> float:
    return config.env_float("OLLAMA_TIMEOUT", OLLAMA_TIMEOUT)


def _preflight_ttl() -> float:
    return config.env_float("OLLAMA_PREFLIGHT_TTL", 5.0)


def _cooldown() -> float:
    return config.env_float("OLLAMA_COOLDOWN", 30.0)


def _mark_offline(reason: str) -> None:
    global _offline_until, _offline_reason, _last_ok_at
    with _state_lock:
        _offline_until = time.monotonic() + max(0.0, _cooldown())
        _offline_reason = reason
        _last_ok_at = 0.0


def _mark_online() -> None:
    global _offline_until, _offline_reason, _last_ok_at
    with _state_lock:
        _offline_until = 0.0
        _offline_reason = ""
        _last_ok_at = time.monotonic()


def _offline_remaining() -> float:
    with _state_lock:
        return max(0.0, _offline_until - time.monotonic())


def reset_ollama_state() -> None:
    """Réinitialise le disjoncteur (utile pour les tests)."""
    global _offline_until, _offline_reason, _last_ok_at
    with _state_lock:
        _offline_until = 0.0
        _offline_reason = ""
        _last_ok_at = 0.0


def _cache_key(cv_text: str, jd_text: str) -> str:
    payload = (
        f"{PROMPT_VERSION}|||{_model()}|||"
        f"{(cv_text or '').strip()}|||{(jd_text or '').strip()}"
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _ram_get(key: str) -> Optional[dict]:
    with _state_lock:
        value = _llm_cache.get(key)
        if value is not None:
            _llm_cache.move_to_end(key)
        return value


def _ram_put(key: str, value: dict) -> None:
    with _state_lock:
        _llm_cache[key] = value
        _llm_cache.move_to_end(key)
        while len(_llm_cache) > MAX_CACHE_SIZE:
            _llm_cache.popitem(last=False)


def clear_llm_cache() -> None:
    """Vide le cache RAM du LLM (le cache DB reste disponible)."""
    with _state_lock:
        _llm_cache.clear()


def _db_cache_get(key: str) -> Optional[dict]:
    """Cherche un résultat LLM dans history.db via le hash du contenu."""
    try:
        from db.models import Analysis, HistorySession

        db = HistorySession()
        try:
            row = (
                db.query(Analysis)
                .filter(
                    Analysis.content_hash == key,
                    Analysis.llm_used == 1,
                    Analysis.result_json != "",
                )
                .order_by(Analysis.created_at.desc())
                .first()
            )
            if row and row.result_json:
                print(f"[llm] Cache DB trouvé pour le hash {key[:12]}… — Ollama non appelé")
                return json.loads(row.result_json)
        finally:
            db.close()
    except Exception as exc:
        print(f"[llm] Erreur cache DB (non bloquant) : {exc}")
    return None


def _db_cache_put(key: str, result: dict) -> None:
    """Stocke un résultat LLM dans history.db comme entrée de cache anonyme."""
    try:
        from db.models import Analysis, HistorySession

        db = HistorySession()
        try:
            existing = (
                db.query(Analysis)
                .filter(Analysis.content_hash == key, Analysis.llm_used == 1)
                .first()
            )
            if not existing:
                row = Analysis(
                    user_id=0,
                    content_hash=key,
                    result_json=json.dumps(result, ensure_ascii=False),
                    llm_used=1,
                    cv_name="__cache__",
                )
                db.add(row)
                db.commit()
        finally:
            db.close()
    except Exception as exc:
        print(f"[llm] Erreur écriture cache DB (non bloquant) : {exc}")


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
- Keep your scores consistent with the computed signals provided below.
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
{signals}
Respond with the JSON object only."""


def _model_installed(model: str, names) -> bool:
    wanted = (model or "").strip().lower()
    if not wanted:
        return False
    base = wanted.split(":")[0]
    for name in names:
        candidate = str(name or "").strip().lower()
        if not candidate:
            continue
        if candidate == wanted:
            return True
        if base and base in candidate:
            return True
    return False


async def _fetch_tags_async(timeout: float):
    host = _host()
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=min(timeout, 1.5))
    ) as client:
        response = await client.get(f"{host}/api/tags")
        response.raise_for_status()
        return [m.get("name", "") for m in response.json().get("models", [])]


def _fetch_tags_sync(timeout: float):
    host = _host()
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(timeout, 1.5))) as client:
        response = client.get(f"{host}/api/tags")
        response.raise_for_status()
        return [m.get("name", "") for m in response.json().get("models", [])]


def _exc_text(exc: BaseException) -> str:
    """Texte d'erreur lisible (certaines exceptions httpx ont un message vide)."""
    text = str(exc).strip()
    return text or type(exc).__name__


def _status_message(ok: bool, names, model: str, host: str) -> str:
    if ok:
        return f"Ollama OK — modèle '{model}' disponible"
    return (
        f"Ollama tourne sur {host} mais le modèle '{model}' n'est pas installé.\n"
        f"Modèles installés : {names}\n"
        f"Corriger avec : ollama pull {model}"
    )


async def check_ollama_available_async(timeout: Optional[float] = None) -> tuple[bool, str]:
    """Vérifie rapidement que le serveur Ollama répond et que le modèle est installé."""
    host, model = _host(), _model()
    t = timeout if timeout is not None else config.env_float("OLLAMA_HEALTH_TIMEOUT", 2.0)
    try:
        names = await _fetch_tags_async(t)
    except Exception as exc:
        msg = f"Ollama inaccessible sur {host} ({_exc_text(exc)})"
        _mark_offline(msg)
        return False, msg
    installed = _model_installed(model, names)
    msg = _status_message(installed, names, model, host)
    if installed:
        _mark_online()
    else:
        _mark_offline(msg)
    return installed, msg


def check_ollama_available() -> tuple[bool, str]:
    """Version synchrone de la vérification de disponibilité d'Ollama."""
    host, model = _host(), _model()
    t = config.env_float("OLLAMA_HEALTH_TIMEOUT", 2.0)
    try:
        names = _fetch_tags_sync(t)
    except Exception as exc:
        msg = f"Ollama inaccessible sur {host} ({_exc_text(exc)})"
        _mark_offline(msg)
        return False, msg
    installed = _model_installed(model, names)
    msg = _status_message(installed, names, model, host)
    if installed:
        _mark_online()
    else:
        _mark_offline(msg)
    return installed, msg


async def _ollama_chat(payload: dict) -> dict:
    """Appelle ``/api/chat`` avec un timeout de connexion court et un retry limité."""
    host = _host()
    timeout = _timeout()
    retries = max(0, config.env_int("OLLAMA_RETRIES", 1))
    last_exc: Optional[Exception] = None

    for attempt in range(retries + 1):
        try:
            client_timeout = httpx.Timeout(
                timeout,
                connect=min(3.0, timeout),
                write=10.0,
                pool=5.0,
            )
            async with httpx.AsyncClient(timeout=client_timeout) as client:
                response = await client.post(f"{host}/api/chat", json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.TimeoutException as exc:
            raise LLMUnavailableError(
                f"Ollama timeout après {timeout:g}s. Essayer d'augmenter OLLAMA_TIMEOUT dans .env"
            ) from exc
        except httpx.ConnectError as exc:
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(0.4 * (attempt + 1))
                continue
            raise LLMUnavailableError(
                f"Impossible de se connecter à Ollama sur {host}. Lancer : ollama serve"
            ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                raise LLMUnavailableError(
                    f"Modèle Ollama introuvable (HTTP 404). Lancer : ollama pull {payload.get('model', _model())}"
                ) from exc
            if status >= 500 and attempt < retries:
                last_exc = exc
                await asyncio.sleep(0.4 * (attempt + 1))
                continue
            raise LLMUnavailableError(f"Ollama HTTP {status}: {exc}") from exc
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(0.4 * (attempt + 1))
                continue
            raise LLMUnavailableError(f"Erreur réseau Ollama : {_exc_text(exc)}") from exc

    raise LLMUnavailableError(f"Erreur Ollama inattendue : {last_exc}")


def _build_payload(cv_text: str, jd_text: str, context: Optional[str]) -> dict:
    signals = ""
    if context and str(context).strip():
        signals = f"\n===== COMPUTED SIGNALS =====\n{str(context).strip()[:900]}\n"
    user_msg = USER_PROMPT_TEMPLATE.format(
        jd_text=(jd_text or "")[:1500],
        cv_text=(cv_text or "")[:3000],
        signals=signals,
    )
    return {
        "model": _model(),
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "stream": False,
        "format": "json",
        "keep_alive": config.env_str("OLLAMA_KEEP_ALIVE", "10m"),
        "options": {
            "temperature": 0.1,
            "num_ctx": 4096,
            "num_predict": config.env_int("OLLAMA_NUM_PREDICT", 1000),
        },
    }


async def analyze_with_llm_async(
    cv_text: str,
    jd_text: str,
    context: Optional[str] = None,
) -> dict:
    key = _cache_key(cv_text, jd_text)

    # Niveau 1 : cache RAM
    ram_value = _ram_get(key)
    if ram_value is not None:
        print("[llm] Cache RAM — Ollama non appelé")
        return ram_value

    # Niveau 2 : cache DB
    db_result = await asyncio.to_thread(_db_cache_get, key)
    if db_result:
        _ram_put(key, db_result)
        return db_result

    # Niveau 3 : disjoncteur + pré-vérification rapide
    remaining = _offline_remaining()
    if remaining > 0:
        with _state_lock:
            reason = _offline_reason
        raise LLMUnavailableError(
            f"Ollama marqué indisponible ({reason or 'erreur récente'}) — "
            f"nouvelle tentative dans {int(remaining) + 1}s"
        )

    if time.monotonic() - _last_ok_at >= _preflight_ttl():
        ok, msg = await check_ollama_available_async()
        if not ok:
            raise LLMUnavailableError(msg)

    print(f"[llm] Pas de cache — appel Ollama ({_model()})…")
    payload = _build_payload(cv_text, jd_text, context)
    try:
        data = await _ollama_chat(payload)
    except LLMUnavailableError as exc:
        _mark_offline(str(exc))
        raise

    content = (data.get("message") or {}).get("content") or data.get("response") or ""
    if not content.strip():
        raise LLMParseError("Ollama a renvoyé une réponse vide.")

    try:
        result = _parse_json_response(content)
    except (json.JSONDecodeError, ValueError) as exc:
        raise LLMParseError(
            f"Impossible de parser le JSON LLM : {exc}\nBrut : {content[:300]}"
        ) from exc
    if not isinstance(result, dict):
        raise LLMParseError("La réponse JSON du LLM n'est pas un objet.")

    _ram_put(key, result)
    await asyncio.to_thread(_db_cache_put, key, result)
    _mark_online()
    print("[llm] Résultat mis en cache RAM + DB")
    return result


def _extract_json_object(text: str) -> Optional[dict]:
    """Extrait le premier objet JSON valide trouvé dans un texte."""
    decoder = json.JSONDecoder()
    for idx, char in enumerate(text):
        if char != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(text, idx)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def _clean_json_text(text: str) -> str:
    cleaned = text.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", cleaned)
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    return cleaned


def _parse_json_response(content: str) -> dict:
    text = (content or "").strip()
    if not text:
        raise ValueError("Réponse vide.")

    # Tentative 1 : parse direct
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    # Tentative 2 : bloc markdown ```json ... ```
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        try:
            obj = json.loads(fence.group(1))
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    # Tentative 3 : premier objet JSON valide dans le texte
    extracted = _extract_json_object(text)
    if extracted is not None:
        return extracted

    # Tentative 4 : nettoyage léger (virgules finales, caractères de contrôle, guillemets)
    cleaned = _clean_json_text(text)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    extracted = _extract_json_object(cleaned)
    if extracted is not None:
        return extracted

    raise ValueError("Aucun objet JSON trouvé dans la réponse LLM.")


class LLMUnavailableError(Exception):
    pass


class LLMParseError(Exception):
    pass
