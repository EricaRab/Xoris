# XORIS ATS CHECKER

A self-hosted CV-to-job-description (CV/JD) matching system that combines semantic
embeddings with an optional local LLM (via Ollama) to rank candidates and produce
detailed hiring recommendations.

---
## How It Works

1. The user uploads one or more CV files (PDF or TXT) and a job description (text or file).
2. All documents are cleaned, chunked, and encoded with `all-MiniLM-L6-v2`.
3. CVs are ranked by the cosine similarity between their best-matching chunk and the JD embedding.
4. For detailed analysis, the system calls Ollama (LLaMA 3.2 by default) to produce structured
   JSON covering skill gaps, requirement comparisons, keyword coverage, and suggestions.
5. When Ollama is offline or returns an invalid response, a rule-based fallback is applied
   automatically with no user action required.

---

## Requirements

- Python 3.10 or later
- [Ollama](https://ollama.com) installed and running locally (optional but recommended)
- Node.js is not required (frontend is plain HTML + JS)

---

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/your-org/
cd 

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. (Optional) Install and start Ollama with the default model
# Download Ollama from https://ollama.com, then:
ollama pull llama3.2:3b (2GB) or ollama pull qwen2.5:1.5b (1GB) 
ollama serve
```

---

## Running the Application

```bash
# Start the backend API server
cd backend
uvicorn server:app --host 0.0.0.0 --port 8000 --reload

# The frontend is served automatically at:
# http://localhost:8000
```

---

## Quick-Start Command Set

```bash
# Full setup and launch (copy-paste sequence)
git clone https://github.com/your-org/****
python -m venv .venv && source .venv/bin/activate
pip install fastapi uvicorn httpx sentence-transformers scikit-learn numpy pdfplumber pypdf python-multipart
ollama pull llama3.2:3b
ollama serve &
cd backend && uvicorn server:app --host 0.0.0.0 --port 8000 --reload
```

---

## Configuration

All settings are controlled via environment variables. No configuration file is required.

| Variable         | Default                    | Description                                  |
|------------------|----------------------------|----------------------------------------------|
| `OLLAMA_HOST`    | `http://localhost:11434`   | Base URL of the Ollama server                |
| `OLLAMA_MODEL`   | `llama3.2:3b`              | Model tag to use for LLM analysis            |
| `OLLAMA_TIMEOUT` | `120`                      | Request timeout in seconds                   |

Example:

```bash
OLLAMA_MODEL=llama3.1:8b uvicorn server:app --port 8000
```

---

## API Endpoints

### GET /api/health

Returns service status and Ollama availability.

```json
{
  "status": "ok",
  "ollama_available": true,
  "ollama_model": "llama3.2:3b"
}
```

### POST /api/rank-cvs

Rank multiple CVs against a job description.

Form fields:

| Field              | Type          | Description                          |
|--------------------|---------------|--------------------------------------|
| `jd_text`          | string        | Job description as plain text        |
| `jd_file`          | file          | Job description as PDF or TXT        |
| `cv_files`         | file[]        | One or more CV files (PDF or TXT)    |
| `job_title`        | string        | Optional metadata                    |
| `department`       | string        | Optional metadata                    |
| `experience_level` | string        | Optional metadata                    |

### POST /api/detailed-analyze

Run a full LLM-powered analysis for a single CV.

Form fields mirror `/api/rank-cvs` for the JD, plus:

| Field      | Type    | Description                                       |
|------------|---------|---------------------------------------------------|
| `cv_text`  | string  | CV as plain text                                  |
| `cv_file`  | file    | CV as PDF or TXT                                  |
| `use_llm`  | boolean | Set to `false` to force rule-based fallback mode  |

---

## Scoring Model

| Dimension          | Method                                          |
|--------------------|-------------------------------------------------|
| `overall_score`    | Full-document cosine similarity (0-100)         |
| `skills_match`     | Keyword overlap ratio against COMMON_SKILLS     |
| `experience_match` | Max chunk similarity on experience-related text |
| `education_match`  | Max chunk similarity on education-related text  |
| `keyword_match`    | Proxy from skills overlap (rule-based mode)     |

Match labels: Strong Match (>= 80), Good Match (>= 60), Moderate Match (>= 40), Weak Match (< 40).

---

## Fallback Mode

When Ollama is not available, the system automatically activates rule-based fallback:

- Skill matching via regex against a curated taxonomy
- Partial skill detection via embedding similarity (threshold 0.55)
- Requirement comparison via per-sentence embedding matching
- Suggestions generated from skill gaps and unmatched requirements

A banner is displayed in the UI whenever fallback mode is active.

---

## Supported File Formats

- PDF (text-layer; scanned PDFs without OCR are not supported)
- TXT (UTF-8 encoding)
