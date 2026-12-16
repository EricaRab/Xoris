[🇫🇷 Français](README.md) | **🇬🇧 English**

# Xoris — xMatch: semantic CV / job-offer matching (ATS)

> Web application for candidate pre-screening: it ranks CVs by **semantic similarity** to a job
> offer (embeddings from `all-MiniLM-L6-v2` + our own cosine implementation, ChromaDB cache) and
> produces a **detailed analysis** — through Ollama when available, through a rule-based engine
> otherwise — with user accounts, per-user history and JSON export.

<p align="center">
  <img src="docs/screenshots/04-analyse-detaillee.png" alt="Detailed CV analysis in xMatch" width="900">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-4.2-009688?logo=fastapi&logoColor=white">
  <img alt="sentence-transformers" src="https://img.shields.io/badge/embeddings-all--MiniLM--L6--v2-7C3AED">
  <img alt="Ollama" src="https://img.shields.io/badge/LLM-Ollama%20(optional)-111827">
  <img alt="Tests" src="https://img.shields.io/badge/tests-73%20passed-2ea44f">
  <img alt="No CDN" src="https://img.shields.io/badge/front--end-local%20assets%20(offline)-0f766e">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue">
</p>

---

## Table of contents

- [Project background](#project-background)
- [Application preview](#application-preview)
- [Features](#features)
- [Improvements and reliability work](#improvements-and-reliability-work)
- [Tech stack](#tech-stack)
- [Architecture and pipeline](#architecture-and-pipeline)
- [Databases](#databases)
- [Installation](#installation)
- [Configuration (.env)](#configuration-env)
- [Running the tests](#running-the-tests)
- [API — main endpoints](#api--main-endpoints)
- [Benchmark script](#benchmark-script)
- [Results and performance](#results-and-performance)
- [Project structure](#project-structure)
- [Security](#security)
- [Known limitations and future work](#known-limitations-and-future-work)
- [Dependencies and licenses](#dependencies-and-licenses)
- [Team and supervision](#team-and-supervision)
- [License](#license)

---

## Project background

**XORIS** is a **Master's 1st-year research project (TER)** in Computer Science (Université de
Montpellier — Faculty of Sciences, Computer Science Department; LIRMM), academic year
**2025–2026**, titled:

> *"Finding the right profile — Automatic CV analysis with language models"* (original French title:
> *« Trouvez le bon profil — Analyse automatique de CV avec les modèles de langage »*)

Carried out by **Erica RABENARIVO** (22517581), supervised by **Prof. Pascal Poncelet**.

The project starts from a simple observation: traditional Applicant Tracking Systems (ATS) often
rely on keyword matching and miss candidates whose experience is worded differently yet
equivalent. **xMatch** addresses this in two steps:

1. **Fast, deterministic ranking** of several CVs using Sentence-Transformers embeddings,
   chunking (~120 words with overlap), our own cosine similarity and cached vectors in ChromaDB.
2. **Detailed analysis** of a CV (per-criterion scores, matched / partial / missing skills,
   requirement ↔ CV comparison, keyword coverage, recommendation and improvement suggestions):
   produced by the local LLM **`llama3.2:latest` via Ollama** when available, or by a
   **rule-based engine** (embeddings + skill catalogue + keywords) as a fallback. Ollama being
   down never breaks the application.

This repository has been **fixed, restructured and hardened** after the initial TER version
(May 2026): reliability and analysis speed, an offline French user interface, front-end/back-end
bug fixes, automated tests and full documentation.

---

## Application preview

| Candidate ranking | Detailed analysis (continued) |
| :---: | :---: |
| ![Ranking](docs/screenshots/03-classement.png) | ![Detailed analysis — skills, suggestions, requirements, keywords](docs/screenshots/05-analyse-detaillee-suite.png) |
| **Home and CV / offer upload** | **Login / sign-up** |
| ![Home](docs/screenshots/01-accueil.png) | ![Login](docs/screenshots/02-connexion.png) |
| **Analysis history** | **Detailed analysis (summary, recommendation, skills)** |
| ![History](docs/screenshots/06-historique.png) | ![Detailed analysis](docs/screenshots/04-analyse-detaillee.png) |

<p align="center">
  <img src="docs/screenshots/07-mobile.png" alt="Home page on mobile" width="300">
  <br><em>Mobile layout (390 px): responsive design, locally served assets.</em>
</p>

---

## Features

### Visitor (no account)
- Uploads one or more **CVs** (PDF or TXT, drag-and-drop or file picker) and a **job offer**
  (pasted text or PDF/TXT file), with job title, department and experience level.
- **Multi-CV ranking**: overall and per-criterion scores (skills, experience, education,
  keywords), labels (strong / good / moderate / weak), statistics and skill counters.
- **Detailed analysis** of a candidate, without saving, from the ranking or from a single CV.
- **Report download** as JSON.

### Signed-in user (JWT)
Everything above, **plus**:
- **Per-user history** (side panel): list, full view of a saved analysis, deletion.
- **Automatic saving** of the detailed analysis when launched while signed in
  (`POST /api/analyze-and-save`), or **manual saving without recomputation** of a result already
  on screen (`POST /api/history/save`).
- **Strict isolation**: every analysis belongs to one user (anti-IDOR checks on read and delete).

### Analysis pipeline
- **Text cleaning** (`core/preprocessing.py`) and **chunking** by paragraph then sliding window
  of 120 words with 20-word overlap (`core/chunking.py`).
- **Robust PDF reading**: `pdfplumber` then `pypdf` fallback, in-memory cache keyed by SHA-256
  (`core/pdf_reader.py`).
- **Embeddings** `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, L2 normalisation, lazy
  loading, batched encoding) and **cosine similarity in pure NumPy** (`core/embeddings.py`).
- **77-skill catalogue** with aliases (`.NET`, `C++`, `React.js`, `Postgres`…), overridable via
  `SKILLS_FILE` (`core/skills.py`, `backend/data/skills.json`).
- **ChromaDB vector cache** (collections `cv_chunks`, `jd_chunks`) + LRU in-memory cache of
  encoded documents; only missing chunks are encoded.
- **Optional LLM mode**: Ollama (`llama3.2:latest`), availability pre-check, circuit breaker
  after failure, LRU in-memory cache + persistent SQLite cache keyed by content hash, tolerant
  JSON parsing and careful merging with the computed baseline. **Automatic fallback** to the
  rule-based mode.
- **Rule-based mode**: weighted scores from cosine similarity (chunks and full text), matched /
  missing skills and keyword coverage; recommendation, requirement ↔ CV comparisons and
  improvement suggestions generated without an LLM.

---

## Improvements and reliability work

| Before | After |
| --- | --- |
| English UI relying on 3 CDNs (Tailwind, Lucide, Google Fonts) | **French UI**, **100 % local**: compiled `tailwind.css`, `vendor/lucide.min.js`, Inter font in `fonts/` — works offline |
| Slow detailed analyses (embedding cache not reused, blocking calls) | Embeddings reused between ranking and analysis, batched encoding, ChromaDB + LRU cache, expensive work offloaded to the threadpool |
| Ollama could block or fail the whole analysis | 2 s pre-check, **30 s circuit breaker**, 90 s timeout, `keep_alive`, RAM + DB cache, **guaranteed rule-based fallback** |
| `scikit-learn` required for plain cosine | Cosine and similarity implemented in **pure NumPy** (dependency removed from `requirements.txt`) |
| "Save" button recomputed the analysis or failed | `POST /api/history/save` stores the already-computed result, with no new upload or LLM call |
| Front-end bug: "Import a file" mode for the offer sent empty text | Only `jd_file` is sent in file mode; normalised texts exposed by the API for detailed analysis |
| Viewing a history entry: save button wrongly shown, no deletion | Detail rebuilt with `history_id`, deletion `DELETE /api/history/{id}` with confirmation |
| `.hidden` CSS defeated by stylesheet order (modal, Ollama pill wrongly visible) | Display rules fixed, responsive pill and properly hidden modal |
| No automated tests, `.env` loaded with `override=True` | **73 pytest tests** (unit, API, security), centralised configuration without overriding the environment |

---

## Tech stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.10+, FastAPI 4.2, Uvicorn, Pydantic, SQLAlchemy 2 (SQLite WAL mode) |
| **NLP / ML** | `sentence-transformers` (`all-MiniLM-L6-v2`, 384 dim), PyTorch, NumPy, pdfplumber, pypdf |
| **Local LLM** | Ollama + `llama3.2:latest` (*optional*, async HTTP calls via `httpx`) |
| **Vector database** | ChromaDB (persistent cache of chunk embeddings) |
| **Authentication** | JWT HS256 (`python-jose`), password hashing with `passlib[bcrypt]` |
| **Frontend** | Vanilla HTML + JavaScript SPA, Tailwind CSS v3.4 compiled locally, Lucide 1.92 icons (UMD), Inter font — **no CDN** |
| **Tests** | pytest, `fastapi.testclient` |

---

## Architecture and pipeline

```mermaid
flowchart LR
    subgraph Client["Frontend SPA (frontend/)"]
        UI["index.html + app.js<br/>Tailwind · Lucide · Inter (local)"]
    end

    subgraph API["FastAPI backend (backend/)"]
        S["server.py<br/>/api/rank-cvs · /api/detailed-analyze<br/>/api/analyze-and-save · /api/health"]
        A["routers/<br/>auth (JWT) · history"]
        P["analysis.py<br/>scores · LLM/rules merge"]
        E["core/<br/>preprocessing · chunking<br/>embeddings · skills · pdf_reader"]
        L["llm.py<br/>Ollama + circuit breaker + cache"]
        V["vector_store.py<br/>ChromaDB + LRU cache"]
    end

    subgraph Data["Local storage"]
        U[("users.db")]
        H[("history.db")]
        C[("chroma_db/")]
    end

    O["Ollama<br/>llama3.2:latest (optional)"]
    HF["Hugging Face<br/>all-MiniLM-L6-v2 (first run)"]

    UI -->|"HTTP / JSON + JWT"| S
    S --> A
    S --> P
    P --> E
    P --> L
    P --> V
    A --> U
    A --> H
    L -->|"result cache"| H
    V --> C
    L -.->|"when available"| O
    E -.->|"download / local cache"| HF
```

**How a detailed analysis flows**

```mermaid
sequenceDiagram
    autonumber
    participant F as xMatch frontend
    participant API as FastAPI
    participant AN as analysis.py
    participant VS as ChromaDB
    participant LLM as llm.py / Ollama
    participant DB as history.db

    F->>API: POST /api/analyze-and-save (CV + offer + metadata)
    API->>API: PDF/TXT reading (threadpool, MAX_UPLOAD_MB limit)
    API->>AN: detailed_analyze(cv, jd, use_llm=true)
    AN->>VS: CV and offer embeddings (cache by hash + model)
    VS-->>AN: reused vectors or batched encoding
    AN->>AN: baseline scores (cosine, skills, keywords)
    alt Ollama available
        AN->>LLM: analyze_with_llm_async(cv, jd, context)
        LLM->>LLM: RAM cache / DB cache (content_hash)
        LLM-->>AN: JSON (scores, skills, requirements…)
        AN->>AN: tolerant merge with the baseline
    else Ollama missing, timeout or invalid answer
        AN->>AN: rule-based mode (deterministic baseline), circuit breaker opens
    end
    AN-->>API: result + analysis_mode, _llm_used
    API->>DB: save (without raw texts) + content_hash
    API-->>F: full JSON
```

**TER steps covered**

| Step | Content | Files |
| --- | --- | --- |
| 1 | Application name | xMatch |
| 2 | Embeddings + cosine | `core/embeddings.py` |
| 3 | Toy dataset | `toy_dataset/` |
| 4 | Cosine score + ranking | `analysis.py` |
| 5 | Chunking | `core/chunking.py` |
| 6 | Web + PDF | `server.py`, `core/pdf_reader.py` |
| 7 | PDF to chunking | `core/pdf_reader.py`, `vector_store.py` |
| 8 | Web app: upload + scores + UI | `frontend/` |
| 9 | Ollama (local LLM) | `llm.py` |
| Bonus | JWT authentication + per-user history | `auth.py`, `routers/`, `db/` |
| Bonus | ChromaDB vector database (cache) | `vector_store.py` |

---

## Databases

Three local stores, created automatically on first start:

| Store | Purpose | Details |
| --- | --- | --- |
| `backend/db/users.db` | User accounts | `users` table: unique username and e-mail (case-insensitive), bcrypt-hashed password, creation date |
| `backend/db/history.db` | History and LLM cache | `analyses` table: full JSON result, job metadata, offer snippet, overall score, `match_label`, `llm_used`, `content_hash`, `user_id` (owner or `0` for a cache entry) |
| `backend/chroma_db/` | Vector cache | Collections `cv_chunks` and `jd_chunks`: chunk vectors and texts, keyed by a SHA-256 hash (name + content + embedding model) |

```mermaid
erDiagram
    USERS ||--o{ ANALYSES : "owns"
    USERS {
        int id PK
        string username UK
        string email UK
        string password_hash
        datetime created_at
    }
    ANALYSES {
        int id PK
        int user_id FK
        string job_title
        string department
        string experience_level
        string jd_snippet
        string cv_name
        int overall_score
        string match_label
        text result_json
        int llm_used
        string content_hash
        datetime created_at
    }
    CV_CHUNKS {
        string chunk_id PK
        string document_id
        text document
        vector embedding
        json metadata
    }
    JD_CHUNKS {
        string chunk_id PK
        string document_id
        text document
        vector embedding
        json metadata
    }
```

> ChromaDB is only an **embedding cache**: similarity (cosine) is entirely computed by our own
> code (`core/embeddings.py`, `analysis.py`).
> Raw CV and offer texts are **not** persisted in `history.db`.

---

## Installation

### Prerequisites

- **Python 3.10 or newer** (tested with Python 3.13, Windows / Linux / macOS);
- **Ollama** *(optional)* for the local LLM analysis — without Ollama, the application runs on
  the rule-based engine;
- ~500 MB of disk space for dependencies and the embedding model (downloaded automatically on
  first run from Hugging Face, then cached locally).

### 1. Clone and install dependencies

```bash
git clone https://github.com/EricaRab/Xoris.git
cd Xoris/backend

python -m venv venv

# Windows (PowerShell)
.\venv\Scripts\Activate.ps1
# Linux / macOS
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure the environment

```bash
# from backend/
cp .env.example .env        # Windows: Copy-Item .env.example .env
```

Edit `backend/.env` and **replace `SECRET_KEY`** with a random key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

All other variables are optional (see [Configuration](#configuration-env)).

### 3. Ollama (optional)

```bash
ollama serve                 # if the service is not already running
ollama pull llama3.2:latest
```

Without Ollama, the header pill reads "Ollama hors ligne — mode règles" and detailed analyses
are produced by the rule-based engine.

### 4. Start the server

```bash
# from backend/, virtual environment activated
uvicorn server:app --reload --port 8000
```

Open **http://localhost:8000**: the frontend is served directly by FastAPI.
The SQLite databases and the ChromaDB folder are created automatically at startup.

> The first analysis downloads the `all-MiniLM-L6-v2` model (~90 MB) and loads it into memory
> (a few seconds); subsequent ones are much faster.

---

## Configuration (.env)

See [`backend/.env.example`](backend/.env.example). Variables already defined in the system
environment take precedence over the `.env` file.

| Variable | Default | Description |
| --- | --- | --- |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama server URL |
| `OLLAMA_MODEL` | `llama3.2:latest` | Model used for the detailed analysis |
| `OLLAMA_TIMEOUT` | `90` | Maximum duration of an LLM call (seconds) |
| `OLLAMA_HEALTH_TIMEOUT` | `2` | Availability check timeout (`/api/tags`) |
| `OLLAMA_RETRIES` | `1` | Extra attempts on network error / HTTP 5xx |
| `OLLAMA_COOLDOWN` | `30` | Circuit breaker duration (s) after a failure |
| `OLLAMA_PREFLIGHT_TTL` | `5` | Validity (s) of the last successful check |
| `OLLAMA_KEEP_ALIVE` | `10m` | How long Ollama keeps the model in memory |
| `OLLAMA_NUM_PREDICT` | `1000` | Maximum number of generated tokens |
| `LLM_CACHE_MAX` | `200` | Size of the LLM response LRU cache |
| `SECRET_KEY` | development key | **JWT signing key — set it in production** (legacy name `JWT_SECRET` still accepted) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | JWT token lifetime (24 h) |
| `EMBED_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Embedding model (384 dimensions) |
| `EMBED_DEVICE` | auto-detect | Force `cpu` or `cuda` |
| `CHROMA_DIR` | `backend/chroma_db` | ChromaDB vector store folder |
| `USERS_DB_URL` | `sqlite:///.../users.db` | SQLAlchemy URL of the users database |
| `HISTORY_DB_URL` | `sqlite:///.../history.db` | SQLAlchemy URL of the history database |
| `SKILLS_FILE` | `backend/data/skills.json` | Custom skill catalogue |
| `MAX_UPLOAD_MB` | `10` | Maximum upload size (HTTP 413 above it) |
| `CORS_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Allowed origins (comma-separated; `*` accepted) |

---

## Running the tests

The tests use **temporary, isolated** SQLite databases, ChromaDB folder and environment
variables: they never touch your data or configuration.

```bash
# from backend/ (or root), virtual environment activated
pip install -r requirements-dev.txt     # requirements.txt + pytest
cd ..                                    # project root (where pytest.ini lives)
pytest
```

Expected result: **73 tests pass** in about fifteen seconds (the embedding model is already
cached; Ollama is not required).

| File | Coverage |
| --- | --- |
| `tests/test_text_processing.py` | Cleaning, chunking (sliding window, overlap), PDF reading (minimal generated PDFs, cache, invalid input) |
| `tests/test_skills.py` | JSON catalogue, aliases, word boundaries (`C++`, `C#`, `.NET`), keyword extraction, `SKILLS_FILE` override |
| `tests/test_embeddings.py` | Single model load, L2 normalisation, vector/matrix cosine, edge cases, semantic ordering |
| `tests/test_ranking.py` | Toy dataset ranking (CV3 > CV2 > CV1, score bounds), rule-based detailed analysis, tolerant LLM merge, fallback on LLM failure |
| `tests/test_llm.py` | JSON parsing (Markdown fences, curly quotes, trailing commas), cache key, LRU RAM cache, DB cache, circuit breaker, mocked Ollama calls, payload |
| `tests/test_api.py` | `/api/health`, local assets without CDN, OpenAPI, register/login/`me`, validation, error statuses, ranking (TXT and PDF), detailed analysis, `analyze-and-save`, history, anti-IDOR, deletion, pagination |

Notes:
- the LLM fallback test checks that the API responds in rule-based mode even when Ollama is
  unreachable (closed port);
- the tests require neither Ollama nor an Internet connection (once the embedding model is cached).

---

## API — main endpoints

Interactive documentation generated by FastAPI: **http://localhost:8000/docs**.

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/health` | — | Server, Ollama, ChromaDB status and collection statistics |
| `GET` | `/api/vector-stats` | — | Number of chunks stored in ChromaDB |
| `POST` | `/api/auth/register` | — | Creates an account (`username`, `email`, `password`) and returns a JWT |
| `POST` | `/api/auth/login` | — | Login (form `username` / `password`), returns `access_token` |
| `GET` | `/api/auth/me` | JWT | Signed-in user's profile |
| `POST` | `/api/rank-cvs` | — | Ranks several CVs (`cv_files`, `jd_text` or `jd_file`, job metadata) |
| `POST` | `/api/detailed-analyze` | — | Detailed analysis of one CV (`cv_text` or `cv_file`, `jd_text` or `jd_file`, `use_llm`) |
| `POST` | `/api/analyze-and-save` | JWT | Detailed analysis **and** saving to history |
| `GET` | `/api/history/` | JWT | Paginated user history (`limit` 1–100, `offset`) |
| `POST` | `/api/history/save` | JWT | Saves an already-computed result, **with no recomputation** |
| `GET` | `/api/history/{id}` | JWT | Full analysis (404 if it belongs to another user) |
| `DELETE` | `/api/history/{id}` | JWT | Deletes an analysis (204) |

Notes:
- the `_cv_text` / `_jd_text` / `_cv_texts` fields returned by analysis endpoints are meant for
  the frontend (to avoid a second upload) and are **never stored** in `history.db`;
- `match_label` remains in English in the API (`Strong Match`, `Good Match`, `Moderate Match`,
  `Weak Match`) for compatibility; the frontend displays French labels.

Example:
```bash
curl -X POST http://localhost:8000/api/rank-cvs \
  -F "cv_files=@toy_dataset/CV3_Data_Engineer.txt" \
  -F "cv_files=@toy_dataset/CV2_Backend_Python.txt" \
  -F "cv_files=@toy_dataset/CV1_Frontend_React.txt" \
  -F "jd_text=<toy_dataset/Offre.txt" \
  -F "job_title=Data Engineer / NLP Engineer" \
  -F "department=R&D" -F "experience_level=Junior"
```

---

## Benchmark script

`benchmark_latency.py` measures the HTTP latency of an endpoint for a set of CV files and an
offer, with warm-up, then writes statistics (median, mean, min, max, runs) to a CSV file.

```bash
python benchmark_latency.py \
  --case "Toy ranking" \
  --endpoint http://127.0.0.1:8000/api/rank-cvs \
  --jd toy_dataset/Offre.txt \
  --cvs toy_dataset/CV1_Frontend_React.txt toy_dataset/CV2_Backend_Python.txt toy_dataset/CV3_Data_Engineer.txt \
  --repeats 10 --warmup 1 \
  --output benchmark_results.csv
```

For `/api/detailed-analyze` or `/api/analyze-and-save`, add `--token <JWT>` if a token is
required; the script sends `use_llm=false` to measure the rule-based mode.

---

## Results and performance

### Toy dataset (`toy_dataset/`)

Offer: *Data Engineer / NLP Engineer* — CV1 (Frontend React), CV2 (Backend Python), CV3 (Data
Engineer). Expected and obtained ranking (`expected_results.csv/.json`):

| Rank | CV | Overall score | Skills | Experience | Education | Keywords |
| :---: | --- | :---: | :---: | :---: | :---: | :---: |
| 1 | CV3 — Data Engineer | **83 %** | 93 % | 76 % | 76 % | 93 % |
| 2 | CV2 — Backend Python | **60 %** | 81 % | 64 % | 54 % | 81 % |
| 3 | CV1 — Frontend React | **44 %** | 43 % | 56 % | 43 % | 43 % |

*Scores observed in the TER report; automated tests tolerate small variations across dependency versions.*

### Benchmarks from the TER report (May 2026)

Measured over 10 repetitions (+ 1 warm-up):

| Version | Endpoint | Median | Mean | Min | Max |
| --- | --- | :---: | :---: | :---: | :---: |
| V0 | `/api/rank-cvs` | 0.49 s | 0.92 s | 0.47 s | 4.78 s |
| V1 | `/api/rank-cvs` | 0.48 s | 0.48 s | 0.46 s | 0.52 s |
| V2 | `/api/rank-cvs` | 0.54 s | 0.54 s | 0.52 s | 0.55 s |
| V3 | `/api/rank-cvs` | 0.48 s | 0.49 s | 0.46 s | 0.56 s |

Detailed analysis (`/api/detailed-analyze`, 3 successive calls): **24.40 s → 1.27 s → 0.68 s**
(≈ **×36**, **−97.2 %**) thanks to the embedding cache (ChromaDB) and the LLM response cache.

Functional tests in the report: 8/9 passed, 1 partial (complex PDF extraction).

### Indicative local measurements (supplementary)

Measurements taken during development on CPU, **without Ollama** (rule-based mode; they depend
on the machine and do not replace the report figures):

- model loading + first embeddings: ~10.9 s;
- ranking of the 3 toy CVs once the model is loaded: **~0.11 s**;
- detailed analysis in rule-based mode (`use_llm=false`): **0.12–0.27 s**;
- first call with `use_llm=true` and no Ollama: ~3.1 s (pre-check), then immediate fallback to
  rule-based mode for the rest of the circuit-breaker window.

---

## Project structure

```
Xoris/
├── backend/
│   ├── config.py              # .env loading without override, JWT key, helpers
│   ├── server.py              # FastAPI API + static frontend hosting
│   ├── analysis.py            # ranking, scores, detailed analysis, LLM/rules merge
│   ├── llm.py                 # Ollama: circuit breaker, RAM/DB cache, JSON parsing
│   ├── vector_store.py        # ChromaDB + LRU in-memory document cache
│   ├── auth.py                # JWT HS256
│   ├── core/
│   │   ├── preprocessing.py   # text cleaning
│   │   ├── chunking.py        # chunking (~120 words, 20-word overlap)
│   │   ├── embeddings.py      # all-MiniLM-L6-v2 + NumPy cosine
│   │   ├── skills.py          # skill extraction
│   │   └── pdf_reader.py      # pdfplumber + pypdf, SHA-256 cache
│   ├── data/skills.json       # skill catalogue (77 entries + aliases)
│   ├── db/models.py           # users.db + history.db (SQLite WAL)
│   ├── routers/
│   │   ├── auth_router.py     # /api/auth/*
│   │   └── history_router.py  # /api/history/*
│   ├── .env.example           # configuration template
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── index.html
│   ├── app.js
│   ├── styles.css
│   ├── tailwind.config.js     # Tailwind configuration (rebuilds)
│   ├── src/input.css
│   ├── tailwind.css           # compiled Tailwind v3.4 (local)
│   ├── vendor/lucide.min.js   # Lucide 1.92 icons (local)
│   ├── fonts/inter-latin.woff2# Inter variable font (local)
│   ├── xmatch.png
│   └── xmatch_symbole.png
├── tests/                     # 73 pytest tests + minimal PDF factory
├── toy_dataset/               # Offre.txt, CV1/CV2/CV3, expected_results.*
├── docs/screenshots/          # screenshots used in this README
├── benchmark_latency.py
├── pytest.ini
├── .gitignore
├── LICENSE
└── README.md / README.en.md
```

**Rebuilding Tailwind CSS** (only if you change classes in `index.html` or `app.js`): with the
standalone Tailwind CSS v3.4 binary:

```bash
cd frontend
tailwindcss -c tailwind.config.js -i src/input.css -o tailwind.css --minify
```

---

## Security

- **Passwords** hashed with bcrypt (`passlib`), never stored in clear text;
- **JWT HS256 tokens** signed with `SECRET_KEY` (must be set in production; a warning is printed
  at startup when the default key is used);
- **History isolation**: every query filters on `user_id` (read, delete) → another user receives
  `404`;
- **Validation**: username (3–32 characters), e-mail and password (6 characters minimum)
  validated at sign-up; errors returned in French;
- **Upload limits** (`MAX_UPLOAD_MB`, HTTP 413), PDF/TXT decoding performed outside the async
  event loop;
- **Restricted CORS** to configured origins (local server by default);
- **Sensitive data**: full CV and offer texts are not stored in history (only a 300-character
  offer snippet is kept);
- **Local processing**: CVs never leave the machine; embeddings and the LLM run locally.

---

## Known limitations and future work

- **Skill catalogue**: the 77 skills are defined in `data/skills.json` (hard-coded, overridable
  via `SKILLS_FILE`). Broader extraction (NER, specialised models) would improve recall on rare
  skills;
- **LLM variability**: `llama3.2:latest` may produce different or malformed answers; tolerant
  merging and the rule-based fallback limit the impact, but LLM scores remain indicative;
- **PDF**: multi-column, scanned or image-only PDFs are not read properly (no OCR); `pdfplumber`
  then `pypdf` cover standard text-based PDFs;
- **Language**: the embedding pipeline is tuned for English (`all-MiniLM-L6-v2`) and the skill
  catalogue is mostly English; multilingual support remains future work;
- **Scope**: no advanced multi-user management (roles, teams), no PDF report export (JSON export
  is available), no job queue for very large CV batches;
- **Local SQLite / ChromaDB**: suitable for single-server use; scaling up would require
  PostgreSQL and a dedicated vector service;
- **Security**: plan for HTTPS, a strong `SECRET_KEY` and a data retention policy in production.

---

## Dependencies and licenses

| Component | License |
| --- | --- |
| FastAPI, Uvicorn, Pydantic, SQLAlchemy, python-dotenv, pdfplumber | MIT / BSD |
| `sentence-transformers` | Apache-2.0 |
| PyTorch | BSD-3-Clause |
| NumPy | BSD-3-Clause |
| pypdf | BSD-3-Clause |
| ChromaDB | Apache-2.0 |
| `python-jose`, `passlib` | MIT / BSD |
| bcrypt | Apache-2.0 |
| Ollama | MIT |
| Llama 3.2 (`llama3.2:latest`) | Meta Llama 3.2 Community License |
| Tailwind CSS (local build) | MIT |
| Lucide (icons, `frontend/vendor/lucide.min.js`) | ISC |
| Inter font (`frontend/fonts/inter-latin.woff2`) | SIL Open Font License 1.1 |
| `sentence-transformers/all-MiniLM-L6-v2` model | Apache-2.0 |

---

## Team and supervision

- **Erica RABENARIVO** — 22517581
- **Supervisor**: Prof. Pascal Poncelet — LIRMM / Université de Montpellier
- **Programme**: Master 1 Computer Science, Université de Montpellier — 2025–2026

---

## License

This project is distributed under the **MIT** license — see [LICENSE](LICENSE).

[🇫🇷 Version française](README.md)
