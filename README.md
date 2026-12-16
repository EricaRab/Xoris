**🇫🇷 Français** | [🇬🇧 English](README.en.md)

# Xoris — xMatch : matching sémantique CV / offre d'emploi (ATS)

> Application web de présélection de candidats : elle classe des CV par **similarité
> sémantique** avec une offre d'emploi (embeddings `all-MiniLM-L6-v2` + cosinus calculé
> par nos soins, cache ChromaDB) et produit une **analyse détaillée** — par Ollama si
> disponible, en mode règles sinon — avec comptes, historique par utilisateur et export JSON.

<p align="center">
  <img src="docs/screenshots/04-analyse-detaillee.png" alt="Analyse détaillée d'un CV dans xMatch" width="900">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-4.2-009688?logo=fastapi&logoColor=white">
  <img alt="sentence-transformers" src="https://img.shields.io/badge/embeddings-all--MiniLM--L6--v2-7C3AED">
  <img alt="Ollama" src="https://img.shields.io/badge/LLM-Ollama%20(optionnel)-111827">
  <img alt="Tests" src="https://img.shields.io/badge/tests-73%20passed-2ea44f">
  <img alt="Sans CDN" src="https://img.shields.io/badge/front--end-assets%20locaux%20(offline)-0f766e">
  <img alt="Licence" src="https://img.shields.io/badge/licence-MIT-blue">
</p>

---

## Sommaire

- [Contexte du projet](#contexte-du-projet)
- [Aperçu de l'application](#aperçu-de-lapplication)
- [Fonctionnalités](#fonctionnalités)
- [Améliorations et fiabilisation](#améliorations-et-fiabilisation)
- [Stack technique](#stack-technique)
- [Architecture et pipeline](#architecture-et-pipeline)
- [Bases de données](#bases-de-données)
- [Installation](#installation)
- [Configuration (.env)](#configuration-env)
- [Lancer les tests](#lancer-les-tests)
- [API — endpoints principaux](#api--endpoints-principaux)
- [Script de benchmark](#script-de-benchmark)
- [Résultats et performances](#résultats-et-performances)
- [Structure du projet](#structure-du-projet)
- [Sécurité](#sécurité)
- [Limites connues et perspectives](#limites-connues-et-perspectives)
- [Dépendances et licences](#dépendances-et-licences)
- [Équipe et encadrement](#équipe-et-encadrement)
- [Licence](#licence)

---

## Contexte du projet

**XORIS** est un **Travail d'Étude et de Recherche (TER) de Master 1 Informatique** (Université de
Montpellier — Faculté des Sciences, Département Informatique ; LIRMM), année universitaire
**2025–2026**, intitulé :

> *« Trouvez le bon profil — Analyse automatique de CV avec les modèles de langage »*

Réalisé par **Erica RABENARIVO** (22517581), sous l'encadrement du **Pr. Pascal Poncelet**.

Le sujet part d'un constat simple : les ATS (*Applicant Tracking Systems*) traditionnels reposent
souvent sur une correspondance de mots-clés et manquent des candidats dont l'expérience est
formulée différemment mais de façon équivalente. **xMatch** répond à ce problème avec une approche
en deux temps :

1. **Classement rapide et déterministe** de plusieurs CV par embeddings Sentence-Transformers,
   découpage en *chunks* (~120 mots avec chevauchement), similarité cosinus maison et cache des
   vecteurs dans ChromaDB.
2. **Analyse détaillée** d'un CV (scores par critère, compétences validées / partielles /
   manquantes, comparaison exigences ↔ CV, couverture des mots-clés, recommandation et pistes
   d'amélioration) : produite par le LLM local **`llama3.2:latest` via Ollama** quand il est
   disponible, ou par un **moteur de règles** (embeddings + catalogue de compétences + mots-clés)
   en secours. L'application ne tombe jamais en panne à cause d'Ollama.

Ce dépôt a été **corrigé, restructuré et renforcé** après la version initiale du TER (mai 2026) :
fiabilité et vitesse d'analyse, interface hors-ligne en français, corrections de bugs front/back,
tests automatisés et documentation complète.

---

## Aperçu de l'application

| Classement des candidats | Analyse détaillée (suite) |
| :---: | :---: |
| ![Classement](docs/screenshots/03-classement.png) | ![Analyse détaillée — compétences, pistes, exigences, mots-clés](docs/screenshots/05-analyse-detaillee-suite.png) |
| **Accueil et import CV / offre** | **Connexion / inscription** |
| ![Accueil](docs/screenshots/01-accueil.png) | ![Connexion](docs/screenshots/02-connexion.png) |
| **Historique des analyses** | **Analyse détaillée (synthèse, recommandation, compétences)** |
| ![Historique](docs/screenshots/06-historique.png) | ![Analyse détaillée](docs/screenshots/04-analyse-detaillee.png) |

<p align="center">
  <img src="docs/screenshots/07-mobile.png" alt="Accueil sur mobile" width="300">
  <br><em>Affichage mobile (390 px) : mise en page responsive, assets servis localement.</em>
</p>

---

## Fonctionnalités

### Visiteur (sans compte)
- Dépose un ou plusieurs **CV** (PDF ou TXT, glisser-déposer ou sélection) et une **offre
  d'emploi** (texte collé ou fichier PDF/TXT), avec intitulé du poste, service et niveau
  d'expérience.
- **Classement multi-CV** : scores globaux et par critère (compétences, expérience, formation,
  mots-clés), étiquettes (fort / bon / moyen / faible), statistiques et compteurs de compétences.
- **Analyse détaillée** d'un candidat, sans sauvegarde, à partir du classement ou d'un CV unique.
- **Téléchargement du rapport** au format JSON.

### Utilisateur connecté (JWT)
Tout ce qui précède, **plus** :
- **Historique par utilisateur** (panneau latéral) : liste, consultation complète d'une analyse
  enregistrée, suppression.
- **Enregistrement automatique** de l'analyse détaillée lors d'une analyse lancée en étant
  connecté (`POST /api/analyze-and-save`), ou **enregistrement manuel sans recalcul** d'un
  résultat déjà affiché (`POST /api/history/save`).
- **Cloisonnement strict** : chaque analyse appartient à un utilisateur (contrôle anti-IDOR sur
  lecture et suppression).

### Pipeline d'analyse
- **Nettoyage** du texte (`core/preprocessing.py`) et **chunking** par paragraphes puis fenêtre
  glissante de 120 mots avec recouvrement de 20 mots (`core/chunking.py`).
- **Lecture PDF** robuste : `pdfplumber` puis repli `pypdf`, cache mémoire par empreinte SHA-256
  (`core/pdf_reader.py`).
- **Embeddings** `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, normalisation L2,
  chargement paresseux, encodage par lots) et **similarité cosinus en NumPy pur**
  (`core/embeddings.py`).
- **Catalogue de 77 compétences** avec alias (`.NET`, `C++`, `React.js`, `Postgres`…),
  surchargeable via `SKILLS_FILE` (`core/skills.py`, `backend/data/skills.json`).
- **Cache vectoriel ChromaDB** (collections `cv_chunks`, `jd_chunks`) + cache mémoire LRU des
  documents encodés ; seuls les chunks manquants sont encodés.
- **Mode LLM optionnel** : Ollama (`llama3.2:latest`), pré-vérification de disponibilité,
  disjoncteur après échec, cache RAM LRU + cache persistant SQLite par hash de contenu, parsing
  JSON tolérant et fusion prudente avec la base calculée. **Repli automatique** en mode règles.
- **Mode règles** : scores pondérés à partir du cosinus (chunks et texte complet), des compétences
  validées / manquantes et de la couverture des mots-clés ; recommandation, comparaisons
  exigences ↔ CV et suggestions d'amélioration générées sans LLM.

---

## Améliorations et fiabilisation

| Avant | Après |
| --- | --- |
| Interface en anglais, dépendant de 3 CDN (Tailwind, Lucide, Google Fonts) | Interface **en français**, **100 % locale** : `tailwind.css` compilé, `vendor/lucide.min.js`, police Inter dans `fonts/` — fonctionne hors-ligne |
| Analyses détaillées lentes (pas de cache d'embeddings exploité, appels bloquants) | Embeddings réutilisés entre classement et analyse, encodage par lots, ChromaDB + cache LRU, traitements coûteux délégués au *threadpool* |
| Ollama pouvait bloquer ou faire échouer toute l'analyse | Pré-vérification 2 s, **disjoncteur** 30 s, délai max 90 s, `keep_alive`, cache RAM + DB, **repli mode règles garanti** |
| `scikit-learn` requis pour un simple cosinus | Cosinus et similarité implémentés en **NumPy pur** (dépendance retirée de `requirements.txt`) |
| Bouton « Enregistrer » recalculait l'analyse ou échouait | `POST /api/history/save` enregistre le résultat déjà calculé, sans nouvel upload ni LLM |
| Bug front : mode « Importer un fichier » pour l'offre envoyait un texte vide | Seul `jd_file` est envoyé en mode fichier ; textes normalisés exposés par l'API pour l'analyse détaillée |
| Consultation d'un élément d'historique : bouton d'enregistrement affiché à tort, pas de suppression | Détail reconstruit avec `history_id`, suppression `DELETE /api/history/{id}` avec confirmation |
| Motifs CSS `.hidden` écrasés selon l'ordre des feuilles de style (modale, pastille Ollama visibles à tort) | Règles d'affichage corrigées, pastille responsive et modale masquée proprement |
| Aucun test automatisé, configuration `.env` chargée avec `override=True` | **73 tests pytest** (unitaires, API, sécurité), configuration centralisée sans écrasement de l'environnement |

---

## Stack technique

| Couche | Technologies |
| --- | --- |
| **Backend** | Python 3.10+, FastAPI 4.2, Uvicorn, Pydantic, SQLAlchemy 2 (SQLite mode WAL) |
| **NLP / ML** | `sentence-transformers` (`all-MiniLM-L6-v2`, 384 dim), PyTorch, NumPy, pdfplumber, pypdf |
| **LLM local** | Ollama + `llama3.2:latest` (*optionnel*, appel HTTP asynchrone via `httpx`) |
| **Base vectorielle** | ChromaDB (cache persistant des embeddings de chunks) |
| **Authentification** | JWT HS256 (`python-jose`), hachage des mots de passe `passlib[bcrypt]` |
| **Frontend** | SPA HTML + JavaScript vanilla, Tailwind CSS v3.4 compilé localement, icônes Lucide 1.92 (UMD), police Inter — **aucun CDN** |
| **Tests** | pytest, `fastapi.testclient` |

---

## Architecture et pipeline

```mermaid
flowchart LR
    subgraph Client["Frontend SPA (frontend/)"]
        UI["index.html + app.js<br/>Tailwind · Lucide · Inter (locaux)"]
    end

    subgraph API["Backend FastAPI (backend/)"]
        S["server.py<br/>/api/rank-cvs · /api/detailed-analyze<br/>/api/analyze-and-save · /api/health"]
        A["routers/<br/>auth (JWT) · history"]
        P["analysis.py<br/>scores · fusion LLM/règles"]
        E["core/<br/>preprocessing · chunking<br/>embeddings · skills · pdf_reader"]
        L["llm.py<br/>Ollama + disjoncteur + cache"]
        V["vector_store.py<br/>ChromaDB + cache LRU"]
    end

    subgraph Data["Stockage local"]
        U[("users.db")]
        H[("history.db")]
        C[("chroma_db/")]
    end

    O["Ollama<br/>llama3.2:latest (optionnel)"]
    HF["Hugging Face<br/>all-MiniLM-L6-v2 (1er lancement)"]

    UI -->|"HTTP / JSON + JWT"| S
    S --> A
    S --> P
    P --> E
    P --> L
    P --> V
    A --> U
    A --> H
    L -->|"cache résultats"| H
    V --> C
    L -.->|"si disponible"| O
    E -.->|"téléchargement / cache local"| HF
```

**Déroulement d'une analyse détaillée**

```mermaid
sequenceDiagram
    autonumber
    participant F as Frontend xMatch
    participant API as FastAPI
    participant AN as analysis.py
    participant VS as ChromaDB
    participant LLM as llm.py / Ollama
    participant DB as history.db

    F->>API: POST /api/analyze-and-save (CV + offre + métadonnées)
    API->>API: lecture PDF/TXT (threadpool, limite MAX_UPLOAD_MB)
    API->>AN: detailed_analyze(cv, jd, use_llm=true)
    AN->>VS: embeddings du CV et de l'offre (cache par hash + modèle)
    VS-->>AN: vecteurs réutilisés ou encodés par lots
    AN->>AN: scores de base (cosinus, compétences, mots-clés)
    alt Ollama disponible
        AN->>LLM: analyse_with_llm_async(cv, jd, contexte)
        LLM->>LLM: cache RAM / cache DB (content_hash)
        LLM-->>AN: JSON (scores, compétences, exigences…)
        AN->>AN: fusion tolérante avec la base
    else Ollama absent, timeout ou réponse invalide
        AN->>AN: mode règles (base déterministe), disjoncteur actif
    end
    AN-->>API: résultat + analyse_mode, _llm_used
    API->>DB: sauvegarde (sans textes bruts) + content_hash
    API-->>F: JSON complet
```

**Étapes du TER couvertes**

| Étape | Contenu | Fichiers |
| --- | --- | --- |
| 1 | Nom de l'application | xMatch |
| 2 | Embeddings + cosinus | `core/embeddings.py` |
| 3 | Jeu de données jouet | `toy_dataset/` |
| 4 | Score cosinus + classement | `analysis.py` |
| 5 | Chunking | `core/chunking.py` |
| 6 | Web + PDF | `server.py`, `core/pdf_reader.py` |
| 7 | PDF vers chunking | `core/pdf_reader.py`, `vector_store.py` |
| 8 | App web : upload + scores + UI | `frontend/` |
| 9 | Ollama (LLM local) | `llm.py` |
| Bonus | Authentification JWT + historique par utilisateur | `auth.py`, `routers/`, `db/` |
| Bonus | Base vectorielle ChromaDB (cache) | `vector_store.py` |

---

## Bases de données

Trois stockages locaux, créés automatiquement au premier démarrage :

| Stockage | Rôle | Détails |
| --- | --- | --- |
| `backend/db/users.db` | Comptes utilisateurs | Table `users` : nom d'utilisateur et e-mail uniques (insensibles à la casse), mot de passe haché bcrypt, date de création |
| `backend/db/history.db` | Historique et cache LLM | Table `analyses` : résultat JSON complet, métadonnées du poste, extrait d'offre, score global, `match_label`, `llm_used`, `content_hash`, `user_id` (propriétaire ou `0` pour une entrée de cache) |
| `backend/chroma_db/` | Cache vectoriel | Collections `cv_chunks` et `jd_chunks` : vecteurs et textes des chunks, identifiés par un hash SHA-256 (nom + contenu + modèle d'embedding) |

```mermaid
erDiagram
    USERS ||--o{ ANALYSES : "possède"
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

> ChromaDB ne sert que de **cache d'embeddings** : le calcul de similarité (cosinus) reste
> entièrement réalisé par notre code (`core/embeddings.py`, `analysis.py`).
> Les textes bruts des CV et des offres ne sont **pas** persistés dans `history.db`.

---

## Installation

### Prérequis

- **Python 3.10 ou plus récent** (testé avec Python 3.13, Windows / Linux / macOS) ;
- **Ollama** *(optionnel)* pour l'analyse LLM locale — sans Ollama, l'application fonctionne
  avec le moteur de règles ;
- ~500 Mo d'espace disque pour les dépendances et le modèle d'embeddings (téléchargé
  automatiquement au premier lancement depuis Hugging Face, puis mis en cache local).

### 1. Cloner et installer les dépendances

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

### 2. Configurer l'environnement

```bash
# depuis backend/
cp .env.example .env        # Windows : Copy-Item .env.example .env
```

Éditer `backend/.env` et **remplacer `SECRET_KEY`** par une clé aléatoire :

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Toutes les autres variables sont optionnelles (voir [Configuration](#configuration-env)).

### 3. Ollama (optionnel)

```bash
ollama serve                 # si le service n'est pas déjà lancé
ollama pull llama3.2:latest
```

Sans Ollama, la pastille d'en-tête indique « Ollama hors ligne — mode règles » et les analyses
détaillées sont produites par le moteur de règles.

### 4. Lancer le serveur

```bash
# depuis backend/, environnement virtuel activé
uvicorn server:app --reload --port 8000
```

Ouvrir **http://localhost:8000** : le frontend est servi directement par FastAPI.
Les bases SQLite et le dossier ChromaDB sont créés automatiquement au démarrage.

> La première analyse télécharge le modèle `all-MiniLM-L6-v2` (~90 Mo) et le charge en mémoire
> (quelques secondes) ; les suivantes sont bien plus rapides.

---

## Configuration (.env)

Voir [`backend/.env.example`](backend/.env.example). Les variables déjà définies dans
l'environnement du système ont priorité sur le fichier `.env`.

| Variable | Défaut | Description |
| --- | --- | --- |
| `OLLAMA_HOST` | `http://localhost:11434` | URL du serveur Ollama |
| `OLLAMA_MODEL` | `llama3.2:latest` | Modèle utilisé pour l'analyse détaillée |
| `OLLAMA_TIMEOUT` | `90` | Délai maximal d'un appel LLM (secondes) |
| `OLLAMA_HEALTH_TIMEOUT` | `2` | Délai de la vérification de disponibilité (`/api/tags`) |
| `OLLAMA_RETRIES` | `1` | Nombre de tentatives supplémentaires sur erreur réseau / HTTP 5xx |
| `OLLAMA_COOLDOWN` | `30` | Durée du disjoncteur (s) après échec avant nouvelle tentative |
| `OLLAMA_PREFLIGHT_TTL` | `5` | Validité (s) de la dernière vérification réussie |
| `OLLAMA_KEEP_ALIVE` | `10m` | Durée de rétention du modèle en mémoire côté Ollama |
| `OLLAMA_NUM_PREDICT` | `1000` | Nombre maximal de tokens générés |
| `LLM_CACHE_MAX` | `200` | Taille du cache RAM LRU des réponses LLM |
| `SECRET_KEY` | clé de développement | **Clé de signature JWT — à définir en production** (l'ancien nom `JWT_SECRET` reste accepté) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Durée de validité des jetons JWT (24 h) |
| `EMBED_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Modèle d'embeddings (384 dimensions) |
| `EMBED_DEVICE` | détection auto | Force `cpu` ou `cuda` |
| `CHROMA_DIR` | `backend/chroma_db` | Dossier de la base vectorielle ChromaDB |
| `USERS_DB_URL` | `sqlite:///.../users.db` | URL SQLAlchemy de la base utilisateurs |
| `HISTORY_DB_URL` | `sqlite:///.../history.db` | URL SQLAlchemy de la base historique |
| `SKILLS_FILE` | `backend/data/skills.json` | Catalogue de compétences personnalisé |
| `MAX_UPLOAD_MB` | `10` | Taille maximale d'un fichier importé (HTTP 413 au-delà) |
| `CORS_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Origines autorisées (séparées par des virgules ; `*` accepté) |

---

## Lancer les tests

Les tests utilisent des bases SQLite, un dossier ChromaDB et des variables d'environnement
**temporaires et isolés** : ils ne touchent ni à vos données ni à votre configuration.

```bash
# depuis backend/ (ou racine), environnement virtuel activé
pip install -r requirements-dev.txt     # requirements.txt + pytest
cd ..                                    # racine du projet (là où se trouve pytest.ini)
pytest
```

Résultat attendu : **73 tests passent** en une quinzaine de secondes (le modèle d'embeddings
est déjà en cache ; Ollama n'est pas requis).

| Fichier | Couverture |
| --- | --- |
| `tests/test_text_processing.py` | Nettoyage, chunking (fenêtre glissante, chevauchement), lecture PDF (génération de PDF minimaux, cache, entrées invalides) |
| `tests/test_skills.py` | Catalogue JSON, alias, frontières de mots (`C++`, `C#`, `.NET`), extraction de mots-clés, surcharge `SKILLS_FILE` |
| `tests/test_embeddings.py` | Chargement unique du modèle, normalisation L2, cosinus vecteur/matrice, cas limites, ordre sémantique |
| `tests/test_ranking.py` | Classement du jeu de données jouet (CV3 > CV2 > CV1, bornes des scores), analyse détaillée en mode règles, fusion LLM tolérante, repli en cas d'échec LLM |
| `tests/test_llm.py` | Parsing JSON (blocs Markdown, guillemets typographiques, virgules finales), clé de cache, cache RAM LRU, cache DB, disjoncteur, appels Ollama simulés, charge utile |
| `tests/test_api.py` | `/api/health`, assets locaux sans CDN, OpenAPI, inscription/connexion/`me`, validations, rôles des erreurs, classement (TXT et PDF), analyse détaillée, `analyze-and-save`, historique, anti-IDOR, suppression, pagination |

Notes :
- Le test de repli LLM sans Ollama vérifie que l'API répond bien en mode règles même quand
  Ollama est injoignable (port fermé) ;
- les tests n'exigent ni Ollama ni connexion Internet (une fois le modèle d'embeddings en cache).

---

## API — endpoints principaux

Documentation interactive générée par FastAPI : **http://localhost:8000/docs**.

| Méthode | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/health` | — | État du serveur, d'Ollama, de ChromaDB et statistiques des collections |
| `GET` | `/api/vector-stats` | — | Nombre de chunks stockés dans ChromaDB |
| `POST` | `/api/auth/register` | — | Crée un compte (`username`, `email`, `password`) et renvoie un jeton JWT |
| `POST` | `/api/auth/login` | — | Connexion (formulaire `username` / `password`), renvoie `access_token` |
| `GET` | `/api/auth/me` | JWT | Profil de l'utilisateur connecté |
| `POST` | `/api/rank-cvs` | — | Classe plusieurs CV (`cv_files`, `jd_text` ou `jd_file`, métadonnées du poste) |
| `POST` | `/api/detailed-analyze` | — | Analyse détaillée d'un CV (`cv_text` ou `cv_file`, `jd_text` ou `jd_file`, `use_llm`) |
| `POST` | `/api/analyze-and-save` | JWT | Analyse détaillée **et** enregistrement dans l'historique |
| `GET` | `/api/history/` | JWT | Historique paginé de l'utilisateur (`limit` 1–100, `offset`) |
| `POST` | `/api/history/save` | JWT | Enregistre un résultat déjà calculé, **sans recalcul** |
| `GET` | `/api/history/{id}` | JWT | Analyse complète (404 si elle appartient à un autre utilisateur) |
| `DELETE` | `/api/history/{id}` | JWT | Suppression d'une analyse (204) |

Remarques :
- les chemins `_cv_text` / `_jd_text` / `_cv_texts` renvoyés par les endpoints d'analyse servent
  au frontend (éviter un second upload) et ne sont **jamais stockés** dans `history.db` ;
- `match_label` reste en anglais dans l'API (`Strong Match`, `Good Match`, `Moderate Match`,
  `Weak Match`) pour la compatibilité ; le frontend affiche les libellés français.

Exemple :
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

## Script de benchmark

`benchmark_latency.py` mesure la latence HTTP d'un endpoint pour un jeu de fichiers CV et une
offre, avec échauffement, puis écrit les statistiques (médiane, moyenne, min, max, mesures) dans
un CSV.

```bash
python benchmark_latency.py \
  --case "Classement jouet" \
  --endpoint http://127.0.0.1:8000/api/rank-cvs \
  --jd toy_dataset/Offre.txt \
  --cvs toy_dataset/CV1_Frontend_React.txt toy_dataset/CV2_Backend_Python.txt toy_dataset/CV3_Data_Engineer.txt \
  --repeats 10 --warmup 1 \
  --output benchmark_results.csv
```

Pour `/api/detailed-analyze` ou `/api/analyze-and-save`, ajouter `--token <JWT>` si un jeton est
nécessaire ; le script envoie `use_llm=false` pour mesurer le mode règles.

---

## Résultats et performances

### Jeu de données jouet (`toy_dataset/`)

Offre : *Data Engineer / NLP Engineer* — CV1 (Frontend React), CV2 (Backend Python), CV3 (Data
Engineer). Classement attendu et obtenu (`expected_results.csv/.json`) :

| Rang | CV | Score global | Compétences | Expérience | Formation | Mots-clés |
| :---: | --- | :---: | :---: | :---: | :---: | :---: |
| 1 | CV3 — Data Engineer | **83 %** | 93 % | 76 % | 76 % | 93 % |
| 2 | CV2 — Backend Python | **60 %** | 81 % | 64 % | 54 % | 81 % |
| 3 | CV1 — Frontend React | **44 %** | 43 % | 56 % | 43 % | 43 % |

*Scores observés dans le rapport TER ; les tests automatisés tolèrent de légers écarts liés aux versions des dépendances.*

### Benchmarks du rapport TER (mai 2026)

Mesures effectuées sur 10 répétitions (+ 1 échauffement) :

| Version | Endpoint | Médiane | Moyenne | Min | Max |
| --- | --- | :---: | :---: | :---: | :---: |
| V0 | `/api/rank-cvs` | 0,49 s | 0,92 s | 0,47 s | 4,78 s |
| V1 | `/api/rank-cvs` | 0,48 s | 0,48 s | 0,46 s | 0,52 s |
| V2 | `/api/rank-cvs` | 0,54 s | 0,54 s | 0,52 s | 0,55 s |
| V3 | `/api/rank-cvs` | 0,48 s | 0,49 s | 0,46 s | 0,56 s |

Analyse détaillée (`/api/detailed-analyze`, 3 appels successifs) : **24,40 s → 1,27 s → 0,68 s**
(≈ **×36**, **−97,2 %**) grâce au cache des embeddings (ChromaDB) et au cache des réponses LLM.

Tests fonctionnels du rapport : 8/9 validés, 1 partiel (extraction PDF complexe).

### Mesures locales indicatives (complément)

Mesures réalisées en développement sur CPU, **sans Ollama** (mode règles ; elles dépendent de la
machine et ne remplacent pas les chiffres du rapport) :

- chargement du modèle + premières embeddings : ~10,9 s ;
- classement des 3 CV du jeu jouet une fois le modèle chargé : **~0,11 s** ;
- analyse détaillée en mode règles (`use_llm=false`) : **0,12 – 0,27 s** ;
- premier appel avec `use_llm=true` sans Ollama : ~3,1 s (pré-vérification), puis basculement
  immédiat en mode règles pendant le disjoncteur.

---

## Structure du projet

```
Xoris/
├── backend/
│   ├── config.py              # chargement .env sans override, clé JWT, helpers
│   ├── server.py              # API FastAPI + service du frontend statique
│   ├── analysis.py            # classement, scores, analyse détaillée, fusion LLM/règles
│   ├── llm.py                 # Ollama : disjoncteur, cache RAM/DB, parsing JSON
│   ├── vector_store.py        # ChromaDB + cache mémoire LRU des documents
│   ├── auth.py                # JWT HS256
│   ├── core/
│   │   ├── preprocessing.py   # nettoyage du texte
│   │   ├── chunking.py        # découpage (~120 mots, chevauchement 20)
│   │   ├── embeddings.py      # all-MiniLM-L6-v2 + cosinus NumPy
│   │   ├── skills.py          # extraction des compétences
│   │   └── pdf_reader.py      # pdfplumber + pypdf, cache SHA-256
│   ├── data/skills.json       # catalogue de compétences (77 entrées + alias)
│   ├── db/models.py           # users.db + history.db (SQLite WAL)
│   ├── routers/
│   │   ├── auth_router.py     # /api/auth/*
│   │   └── history_router.py  # /api/history/*
│   ├── .env.example           # modèle de configuration
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── index.html
│   ├── app.js
│   ├── styles.css
│   ├── tailwind.config.js     # configuration Tailwind (recompilation)
│   ├── src/input.css
│   ├── tailwind.css           # Tailwind v3.4 compilé (local)
│   ├── vendor/lucide.min.js   # icônes Lucide 1.92 (local)
│   ├── fonts/inter-latin.woff2# police Inter variable (locale)
│   ├── xmatch.png
│   └── xmatch_symbole.png
├── tests/                     # 73 tests pytest + fabrique de PDF minimaux
├── toy_dataset/               # Offre.txt, CV1/CV2/CV3, expected_results.*
├── docs/screenshots/          # captures utilisées dans ce README
├── benchmark_latency.py
├── pytest.ini
├── .gitignore
├── LICENSE
└── README.md / README.en.md
```

**Recompiler le CSS Tailwind** (uniquement si vous modifiez les classes dans `index.html` ou
`app.js`) : avec le binaire autonome Tailwind CSS v3.4 :

```bash
cd frontend
tailwindcss -c tailwind.config.js -i src/input.css -o tailwind.css --minify
```

---

## Sécurité

- **Mots de passe** hachés avec bcrypt (`passlib`), jamais stockés en clair ;
- **Jetons JWT HS256** signés avec `SECRET_KEY` (variable à définir en production ; un
  avertissement est affiché au démarrage si la clé par défaut est utilisée) ;
- **Cloisonnement des historiques** : toutes les requêtes filtrent sur `user_id` (lecture,
  suppression) → un autre utilisateur reçoit `404` ;
- **Validation** : nom d'utilisateur (3–32 caractères), e-mail et mot de passe (6 caractères
  min.) validés à l'inscription ; erreurs renvoyées en français ;
- **Uploads limités** (`MAX_UPLOAD_MB`, HTTP 413), décodage PDF/TXT effectué hors de la boucle
  asynchrone ;
- **CORS restreint** aux origines configurées (le serveur local par défaut) ;
- **Données sensibles** : les textes complets des CV et des offres ne sont pas stockés dans
  l'historique (seul un extrait de 300 caractères de l'offre est conservé) ;
- **Traitement local** : les CV ne quittent pas la machine ; les embeddings et le LLM tournent
  en local.

---

## Limites connues et perspectives

- **Catalogue de compétences** : les 77 compétences sont définies dans `data/skills.json` (en
  dur, surchargeable via `SKILLS_FILE`). Une extraction plus large (NER, modèles spécialisés)
  améliorerait le rappel sur les compétences rares ;
- **Variabilité du LLM** : `llama3.2:latest` peut produire des réponses différentes ou mal
  formées ; la fusion tolérante et le repli mode règles limitent l'impact, mais les scores LLM
  restent indicatifs ;
- **PDF** : les PDF multi-colonnes, scannés ou contenant des images sans couche texte ne sont
  pas ou mal lus (pas d'OCR) ; `pdfplumber` puis `pypdf` couvrent les PDF textuels standard ;
- **Langue** : le pipeline d'embeddings est optimisé pour l'anglais (`all-MiniLM-L6-v2`) et le
  catalogue de compétences est principalement anglophone ; le support multilingue reste une
  perspective ;
- **Périmètre fonctionnel** : pas de gestion multi-utilisateurs avancée (rôles, équipes), pas
  d'export PDF du rapport (export JSON disponible), pas de file d'attente pour de très gros
  volumes de CV ;
- **SQLite / ChromaDB locaux** : adaptés à un usage mono-serveur ; une montée en charge
  nécessiterait PostgreSQL et un service vectoriel dédié ;
- **Sécurité** : prévoir HTTPS, une clé `SECRET_KEY` robuste et une politique de rétention des
  données en production.

---

## Dépendances et licences

| Composant | Licence |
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
| Llama 3.2 (`llama3.2:latest`) | Licence communautaire Meta Llama 3.2 |
| Tailwind CSS (build local) | MIT |
| Lucide (icônes, `frontend/vendor/lucide.min.js`) | ISC |
| Police Inter (`frontend/fonts/inter-latin.woff2`) | SIL Open Font License 1.1 |
| Modèle `sentence-transformers/all-MiniLM-L6-v2` | Apache-2.0 |

---

## Équipe et encadrement

- **Erica RABENARIVO** — 22517581
- **Encadrant** : Pr. Pascal Poncelet — LIRMM / Université de Montpellier
- **Formation** : Master 1 Informatique, Université de Montpellier — 2025–2026

---

## Licence

Ce projet est distribué sous licence **MIT** — voir [LICENSE](LICENSE).

[🇬🇧 English version](README.en.md)
