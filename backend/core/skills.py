"""Dictionnaire de compétences et extraction de mots-clés.

Le catalogue est chargé depuis ``backend/data/skills.json`` (surchargeable avec
la variable d'environnement ``SKILLS_FILE``). Il contient le nom canonique de
chaque compétence et ses alias (``React.js`` → ``React``, ``Postgres`` →
``PostgreSQL``, etc.). Ajouter une compétence ne demande donc aucune
modification du code.

L'extraction gère les termes qui commencent ou finissent par un caractère non
alphanumérique (``C++``, ``C#``, ``.NET``) pour lesquels ``\\b`` serait incorrect.
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SKILLS_FILE = os.path.join(_BASE_DIR, "data", "skills.json")

# Catalogue de secours si le fichier JSON est absent ou illisible.
_FALLBACK_SKILLS: List[Dict[str, object]] = [
    {"name": "Python", "aliases": []},
    {"name": "SQL", "aliases": []},
    {"name": "Git", "aliases": []},
    {"name": "Docker", "aliases": []},
    {"name": "NLP", "aliases": ["Natural Language Processing"]},
    {"name": "Embeddings", "aliases": ["Embedding"]},
    {"name": "Sentence Transformers", "aliases": ["Sentence-Transformers"]},
    {"name": "Cosine Similarity", "aliases": []},
    {"name": "ChromaDB", "aliases": ["Chroma DB", "Chroma"]},
]

STOPWORDS = {
    # Anglais
    "the", "and", "for", "with", "you", "your", "our", "are", "will", "have",
    "this", "that", "from", "they", "their", "can", "not", "but", "has", "was",
    "were", "into", "about", "would", "should", "could", "may", "might",
    "work", "working", "role", "job", "team", "teams", "company", "position",
    "description", "candidate", "candidates", "required", "requirements",
    "responsibilities", "expected", "profile", "nice", "skills", "skill",
    "experience", "experienced", "knowledge", "ability", "strong", "good",
    "using", "use", "used", "build", "building", "develop", "developing",
    "development", "systems", "system", "tools", "tool", "including", "such",
    "more", "most", "other", "also", "than", "then", "when", "where", "which",
    "who", "what", "how", "all", "any", "each", "both", "well", "very", "just",
    "new", "years", "year", "plus", "etc", "via", "per", "out", "own",
    # Français
    "les", "des", "une", "pour", "avec", "dans", "sur", "par", "aux", "ses",
    "son", "sa", "est", "sont", "être", "avoir", "vous", "nous", "votre",
    "notre", "cette", "ces", "qui", "que", "quoi", "dont", "où", "comme",
    "plus", "moins", "très", "bien", "tout", "tous", "toute", "toutes", "sans",
    "sous", "entre", "vers", "chez", "lors", "ainsi", "aussi", "mais", "donc",
    "car", "afin", "poste", "profil", "profil recherché", "compétences",
    "compétence", "expérience", "années", "année", "connaissance", "maîtrise",
    "capacité", "fort", "bonne", "bon", "travailler", "travail", "équipe",
    "entreprise", "candidat", "candidate", "missions", "responsabilités",
}

_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ0-9+#.-]*")


def _parse_catalog(raw_text: str, source: str) -> List[Dict[str, object]]:
    raw = json.loads(raw_text)
    if not isinstance(raw, list):
        raise ValueError("le catalogue doit être une liste JSON")
    catalog: List[Dict[str, object]] = []
    seen = set()
    for item in raw:
        if isinstance(item, str):
            name, aliases = item.strip(), []
        elif isinstance(item, dict) and item.get("name"):
            name = str(item["name"]).strip()
            aliases = [str(a).strip() for a in item.get("aliases", []) if str(a).strip()]
        else:
            continue
        key = name.lower()
        if not name or key in seen:
            continue
        seen.add(key)
        catalog.append({"name": name, "aliases": aliases})
    if not catalog:
        raise ValueError("catalogue vide")
    return catalog


@lru_cache(maxsize=8)
def _catalog_for_file(path: str, mtime_ns: int) -> Tuple[Dict[str, object], ...]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            catalog = _parse_catalog(fh.read(), path)
        return tuple(catalog)
    except Exception as exc:  # pragma: no cover - dépend du système de fichiers
        print(f"[skills] Catalogue {path} illisible ({exc}) — utilisation du catalogue de secours")
        return tuple(dict(item) for item in _FALLBACK_SKILLS)


def _catalog() -> List[Dict[str, object]]:
    path = os.getenv("SKILLS_FILE", DEFAULT_SKILLS_FILE)
    try:
        mtime_ns = os.stat(path).st_mtime_ns
    except OSError:
        mtime_ns = -1
    return [dict(item) for item in _catalog_for_file(path, mtime_ns)]


def _signature(catalog: List[Dict[str, object]]) -> Tuple[Tuple[str, Tuple[str, ...]], ...]:
    return tuple(
        (str(item["name"]), tuple(str(a) for a in item.get("aliases", [])))
        for item in catalog
    )


@lru_cache(maxsize=2048)
def _term_pattern(term: str) -> re.Pattern:
    """Compile un motif qui reconnaît un terme comme mot/expression entière."""
    escaped = re.escape(term.lower())
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])")


@lru_cache(maxsize=8)
def _compiled_catalog(catalog_signature: Tuple[Tuple[str, Tuple[str, ...]], ...]):
    patterns = []
    for name, aliases in catalog_signature:
        terms = [name] + list(aliases)
        compiled = [_term_pattern(t) for t in terms if t]
        patterns.append((name, tuple(compiled)))
    return tuple(patterns)


def _patterns_for(catalog: List[Dict[str, object]]):
    return _compiled_catalog(_signature(catalog))


def skill_names() -> List[str]:
    """Retourne la liste ordonnée des compétences canoniques du catalogue."""
    return [str(item["name"]) for item in _catalog()]


@lru_cache(maxsize=256)
def _extract_skills_cached(text: str, sig: Tuple[Tuple[str, Tuple[str, ...]], ...]) -> Tuple[str, ...]:
    lowered = text.lower()
    found: List[str] = []
    for name, patterns in _compiled_catalog(sig):
        if any(p.search(lowered) for p in patterns):
            found.append(name)
    return tuple(found)


def extract_skills(text: str) -> List[str]:
    """Retourne les compétences du catalogue présentes dans ``text`` (ordre du catalogue)."""
    if not text or not text.strip():
        return []
    catalog = _catalog()
    return list(_extract_skills_cached(text, _signature(catalog)))


def count_skill_mentions(text: str, skill: str) -> int:
    """Compte les occurrences d'une compétence (nom canonique + alias) dans ``text``."""
    if not text or not skill:
        return 0
    lowered = text.lower()
    catalog = _catalog()
    for item in catalog:
        if str(item["name"]).lower() == skill.lower():
            names = [str(item["name"])] + [str(a) for a in item.get("aliases", [])]
            return sum(len(_term_pattern(t).findall(lowered)) for t in names if t)
    return len(_term_pattern(skill).findall(lowered))


def has_skill(text: str, skill: str) -> bool:
    """Vrai si ``skill`` (ou un de ses alias) apparaît dans ``text``."""
    return count_skill_mentions(text, skill) > 0


def extract_keywords(text: str, top_n: int = 8, exclude: Optional[List[str]] = None) -> List[str]:
    """Extrait les mots-clés les plus fréquents d'un texte hors mots vides.

    Utilisé en complément du catalogue de compétences lorsque l'offre ne contient
    aucune compétence technique connue (offres non informatiques).
    """
    if not text or not text.strip() or top_n <= 0:
        return []
    excluded = {e.lower() for e in (exclude or [])}
    counts: Dict[str, int] = {}
    display: Dict[str, str] = {}
    for match in _WORD_RE.finditer(text):
        word = match.group(0).strip(".-")
        if len(word) < 3:
            continue
        low = word.lower()
        if low in STOPWORDS or low in excluded or low.isdigit():
            continue
        counts[low] = counts.get(low, 0) + 1
        display.setdefault(low, word)
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    out: List[str] = []
    for low, _count in ranked:
        candidate = display[low]
        # Regroupe les variantes proches (pluriel simple) et évite les doublons
        if any(candidate.lower() in existing.lower() or existing.lower() in candidate.lower() for existing in out):
            continue
        out.append(candidate)
        if len(out) >= top_n:
            break
    return out
