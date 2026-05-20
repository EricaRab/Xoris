# XORIS — ATS CV Matcher

TER Project — LIRMM / Université de Montpellier  
PHAM Minh Hang · RABENARIVO Erica · FLAGEAT Jean-François

---

## Architecture des bases de données (3 BDD)

```
┌─────────────────────────────────────────────────────────────┐
│                        XORIS                                │
│                                                             │
│  ┌──────────────────┐   ┌──────────────────┐               │
│  │   users.db       │   │   history.db     │               │
│  │  (SQLite)        │   │  (SQLite)        │               │
│  │                  │   │                  │               │
│  │  • users         │   │  • analyses      │               │
│  │    - id          │   │    - id          │               │
│  │    - username    │   │    - user_id     │               │
│  │    - email       │   │    - cv_name     │               │
│  │    - password    │   │    - job_title   │               │
│  │    - created_at  │   │    - score       │               │
│  │                  │   │    - result_json │               │
│  └──────────────────┘   └──────────────────┘               │
│                                                             │
│  ┌──────────────────────────────────────────┐              │
│  │   chroma_db/   (ChromaDB)                │              │
│  │   BDD vectorielle — embeddings des chunks│              │
│  │                                          │              │
│  │  • cv_chunks collection                  │              │
│  │    - embedding (384 dims float32)        │              │
│  │    - document  (texte du chunk)          │              │
│  │    - metadata  (source, index, positions)│              │
│  │                                          │              │
│  │  • jd_chunks collection                  │              │
│  │    (même structure, pour les offres)     │              │
│  └──────────────────────────────────────────┘              │
└─────────────────────────────────────────────────────────────┘
```

**Pourquoi cette séparation ?**
- `users.db` → données relationnelles classiques (login, auth JWT)
- `history.db` → métadonnées des analyses + JSON des résultats
- `chroma_db/` → vecteurs float32 des embeddings (pas adapté à SQLite)

**Important** : ChromaDB stocke les embeddings mais c'est **notre code** qui calcule le cosinus (conformément aux étapes TER). ChromaDB = cache, pas moteur de recherche.

---

## Structure du projet

```
xoris/
├── backend/
│   ├── core/
│   │   ├── preprocessing.py   # Nettoyage texte
│   │   ├── chunking.py        # Découpage chunks (étape 5)
│   │   ├── embeddings.py      # all-MiniLM-L6-v2 (étape 4)
│   │   └── pdf_reader.py      # Extraction PDF (étapes 6-7)
│   ├── db/
│   │   └── models.py          # users.db + history.db
│   ├── routers/
│   │   ├── auth_router.py     # /api/auth/register|login|me
│   │   └── history_router.py  # /api/history/
│   ├── vector_store.py        # ChromaDB — stockage embeddings
│   ├── analysis.py            # Ranking + analyse détaillée
│   ├── auth.py                # JWT + bcrypt
│   ├── llm.py                 # Ollama async + cache (étape 9)
│   ├── server.py              # FastAPI principal
│   └── requirements.txt
└── frontend/
    ├── index.html
    ├── app.js
    └── styles.css
```

---

## Installation

```bash
cd backend
pip install -r requirements.txt
```

## Lancement

```bash
cd backend
uvicorn server:app --reload --port 8000
```

Puis ouvrir : http://localhost:8000

Les 3 BDD se créent automatiquement au premier lancement :
- `backend/users.db`
- `backend/history.db`
- `backend/chroma_db/`

## Ollama (étape 9)

```bash
ollama serve
ollama pull llama3.2:3b
```

Si Ollama absent → fallback automatique (embeddings + règles).

---

## Variables d'environnement

| Variable | Défaut | Description |
|---|---|---|
| OLLAMA_HOST | http://localhost:11434 | URL Ollama |
| OLLAMA_MODEL | llama3.2:3b | Modèle Ollama |
| OLLAMA_TIMEOUT | 180 | Timeout secondes |
| SECRET_KEY | (dev key) | Clé JWT — changer en prod |
| CHROMA_DIR | ./chroma_db | Dossier ChromaDB |
| USERS_DB_URL | sqlite:///users.db | URL users DB |
| HISTORY_DB_URL | sqlite:///history.db | URL history DB |

---

## Étapes TER couvertes

| Étape | Fichier | Statut |
|---|---|---|
| 1 — Nom de l'appli | — | ✅ XORIS |
| 2 — Embeddings + cosinus | core/embeddings.py | ✅ |
| 3 — Jeu de données jouet | data/ | ✅ |
| 4 — Score cosinus + classement | analysis.py | ✅ |
| 5 — Chunking | core/chunking.py | ✅ |
| 6 — Web + PDF | server.py + pdf_reader.py | ✅ |
| 7 — PDF → chunking | core/pdf_reader.py | ✅ |
| 8 — App web upload + scores | frontend/ | ✅ |
| 9 — Ollama | llm.py (async + cache) | ✅ |
| + — Auth (login/register) | auth.py + routers/ | ✅ |
| + — Historique | db/models.py + history_router | ✅ |
| + — BDD vectorielle | vector_store.py (ChromaDB) | ✅ |


OLLAMA_TIMEOUT=180