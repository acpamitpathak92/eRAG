# EKIP — Local Setup Guide

Everything you need to run the backend and frontend on your machine from scratch.

---

## Prerequisites

| Tool | Minimum version | Check |
|------|----------------|-------|
| Python | 3.11 | `python --version` |
| pip | 23+ | `pip --version` |
| Node.js | 18 | `node --version` |
| npm | 9 | `npm --version` |

> **Windows users:** all commands below work in PowerShell or Git Bash. Replace `/` with `\` in paths if you use cmd.exe.

---

## Project layout

```
ekip/                        ← project root (run all commands from here)
├── backend/
│   ├── app/                 ← FastAPI application
│   └── requirements.txt
├── config/
│   ├── config.yaml          ← main tunable settings
│   └── providers/           ← gemini.yaml, groq.yaml, sharepoint.yaml …
├── frontend/                ← React + Vite + TypeScript UI
│   ├── src/
│   └── package.json
├── knowledge/
│   └── sources/             ← drop your PDFs / Markdown / TXT files here
├── scripts/
│   └── seed.py              ← one-shot ingest of everything in knowledge/sources/
├── data/                    ← SQLite cache (created automatically)
└── logs/                    ← log files (created automatically)
```

---

## 1. Backend

### 1a. Create a virtual environment

Run from the **project root** (`ekip/`):

```bash
# create
python -m venv .venv

# activate — macOS / Linux
source .venv/bin/activate

# activate — Windows PowerShell
.venv\Scripts\Activate.ps1

# activate — Windows cmd.exe
.venv\Scripts\activate.bat
```

You should see `(.venv)` at the start of your prompt.

### 1b. Install dependencies

```bash
pip install -r backend/requirements.txt
```

This installs FastAPI, Uvicorn, Pydantic, NumPy, BM25, PyPDF, and the test runner.

### 1c. Create a `.env` file for secrets

Create `backend/.env` (never commit this file):

```env
# ── LLM provider keys (add the one you want to use) ──────────────────────────
GEMINI_API_KEY=your-gemini-api-key-here
GROQ_API_KEY=your-groq-api-key-here

# ── Admin login (defaults are amit / amit if not set) ─────────────────────────
ADMIN_USERNAME=amit
ADMIN_PASSWORD=amit

# ── Optional connectors ───────────────────────────────────────────────────────
# SHAREPOINT_CLIENT_SECRET=...
# GITLAB_TOKEN=...
```

> If you skip this file the app still starts — it just uses the `stub` LLM (returns canned responses) and the default admin credentials `amit / amit`.

### 1d. Choose an LLM provider

Open `config/config.yaml` and set the provider you want:

```yaml
llm:
  # Option A — free, no key needed (returns template answers; good for testing)
  provider: "stub"

  # Option B — Gemini (set GEMINI_API_KEY in backend/.env)
  provider: "gemini"

  # Option C — Groq (set GROQ_API_KEY in backend/.env, free tier available)
  provider: "groq"

  # Option D — priority cascade (tries each in order, falls back to stub)
  providers: ["gemini", "groq", "stub"]
```

Provider model details live in `config/providers/gemini.yaml` and `config/providers/groq.yaml` — no code change needed to switch models.

### 1e. Add knowledge documents

Drop any supported files into `knowledge/sources/`:

| Format | Notes |
|--------|-------|
| `.pdf` | Full text extraction via PyPDF |
| `.md` | Markdown |
| `.txt` | Plain text |
| `.json` | JSON documents |

Then run the seed script to ingest everything:

```bash
python scripts/seed.py
```

You should see output like:
```
ingested [('DotnetQuestionBank', 1, 42), ('leave_policy', 1, 8)]
```

You can also upload files at runtime through the UI (Admin → Upload) or via the API.

### 1f. Start the backend server

```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The server starts at **http://localhost:8000**.

Verify it is up:
```bash
curl http://localhost:8000/api/v1/health
# → {"ok":true,"data":{"status":"ok"},"error":null}
```

Check which LLM is active:
```bash
curl http://localhost:8000/api/v1/config
```

> **Tip:** Keep this terminal open while you work on the frontend.

---

## 2. Frontend

Open a **second terminal** in the project root.

### 2a. Install dependencies

```bash
cd frontend
npm install
```

### 2b. Start the dev server

```bash
npm run dev
```

The UI is now at **http://localhost:5173**.

Open it in your browser. The frontend talks to the backend at `http://localhost:8000` — make sure the backend is already running.

### 2c. Log in as admin (optional)

Click the **Admin** button in the sidebar and enter:

- Username: `amit`  
- Password: `amit`

(or whatever you set in `backend/.env`)

Admin access lets you upload documents, trigger re-ingestion, and delete knowledge entries from the UI.

---

## 3. Running the tests

```bash
cd backend
pytest
```

---

## 4. Configuration reference

All tunables live in `config/config.yaml`. The most commonly changed values:

```yaml
retrieval:
  strategy: "hybrid"   # hybrid | vector | bm25
  top_k: 20            # candidate chunks fetched before reranking
  rerank_top_n: 8      # chunks passed to the LLM after reranking

chunking:
  chunk_size: 800      # characters per chunk
  overlap: 200         # overlap between consecutive chunks

crag:
  min_support_score: 0.35   # rewrite query if best chunk scores below this
  abstain_score: 0.20       # refuse to answer if still below this after rewrite

logging:
  level: "INFO"        # set to DEBUG to see every retrieved chunk in the logs
  dir: "./logs"
```

Environment variables override YAML using the prefix `EKIP_` and double-underscore nesting:

```bash
# e.g. override top_k without editing the file
EKIP_RETRIEVAL__TOP_K=20 uvicorn app.main:app --reload
```

---

## 5. API Reference

All endpoints are under the base path `/api/v1`.  
Base URL: `http://localhost:8000/api/v1`

Every response follows the same envelope:

```json
{ "ok": true, "data": { ... }, "error": null }
```

On failure: `ok` is `false`, `data` is `null`, and `error` contains the message.

---

### Public endpoints (no auth required)

#### `GET /health`
Check whether the backend is running.

```bash
curl http://localhost:8000/api/v1/health
```
```json
{ "ok": true, "data": { "status": "ok" }, "error": null }
```

---

#### `GET /config`
Returns the active runtime configuration — which LLM provider is in use, retrieval strategy, connectors, etc.

```bash
curl http://localhost:8000/api/v1/config
```
```json
{
  "ok": true,
  "data": {
    "llm_configured": ["groq", "stub"],
    "llm_active": "GroqLLM",
    "embeddings": "hash",
    "retrieval": "hybrid",
    "cache": "sqlite",
    "connectors": ["markdown", "txt", "json", "pdf"]
  }
}
```

---

#### `POST /chat`
Ask a question against the knowledge base. This is the main query endpoint.

**Request body:**
```json
{ "query": "What is the leave policy for sick days?" }
```

| Field | Type | Limit | Notes |
|-------|------|-------|-------|
| `query` | string | 1–2000 chars | The question in plain English |

**Response fields:**

| Field | Type | Description |
|-------|------|-------------|
| `query_id` | string | Unique ID for this request |
| `text` | string | The answer text (Markdown) |
| `confidence` | float | 0–1 score; below 0.35 the system abstains |
| `cache_hit` | bool | `true` if answer was served from cache |
| `abstained` | bool | `true` if no reliable answer was found |
| `clarification_needed` | bool | `true` if the question was too vague |
| `clarification_questions` | string[] | Follow-up prompts when clarification is needed |
| `question_type` | string | Detected intent: `factual` `procedural` `comparative` `listing` `explanatory` `definitional` `analytical` `structural` |
| `key_entities` | string[] | Keywords extracted from the query |
| `corrected_query` | string | Non-empty if the query was auto-corrected |
| `citations` | object[] | `{ doc_title, doc_uri, chunk_id }` per cited source |
| `sources` | object[] | `{ doc_title, doc_uri, score, snippet }` — retrieved passages |
| `timings_ms` | object | Stage timings: `cache_ms`, `retrieval_ms`, `llm_ms`, `total_ms` |

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"query": "How many sick days am I entitled to?"}'
```

---

#### `GET /knowledge`
List all documents currently in the knowledge base.

```bash
curl http://localhost:8000/api/v1/knowledge
```
```json
{
  "ok": true,
  "data": [
    {
      "id": "abc123",
      "title": "Leave Policy",
      "source": "markdown",
      "version": 1,
      "chunks": 8,
      "uri": "/path/to/leave_policy.md"
    }
  ]
}
```

---

#### `GET /connectors`
List the names of all active connectors (determined by `connectors.enabled` in `config.yaml`).

```bash
curl http://localhost:8000/api/v1/connectors
```
```json
{ "ok": true, "data": ["markdown", "txt", "json", "pdf"] }
```

---

### Auth endpoints

#### `POST /auth/login`
Obtain an admin token. Required before calling any admin endpoint.

**Request body:**
```json
{ "username": "amit", "password": "amit" }
```

**Response:**
```json
{ "ok": true, "data": { "token": "a3f9c2..." } }
```

Tokens are valid for **24 hours**. Store the token and send it as a header on admin requests:
```
Authorization: Bearer <token>
```

---

#### `POST /auth/logout`
Revoke the current token immediately.

```bash
curl -X POST http://localhost:8000/api/v1/auth/logout \
  -H "Authorization: Bearer <token>"
```

---

### Admin endpoints (require `Authorization: Bearer <token>`)

#### `POST /knowledge/upload`
Upload a file directly from your machine. The file is saved to `knowledge/sources/` and ingested automatically.

```bash
curl -X POST http://localhost:8000/api/v1/knowledge/upload \
  -H "Authorization: Bearer <token>" \
  -F "file=@/path/to/document.pdf"
```

**Response:**
```json
{
  "ok": true,
  "data": {
    "file": "document.pdf",
    "ingested": [{ "id": "abc123", "title": "Document", "chunks": 12 }]
  }
}
```

Supported file types: `.pdf` `.md` `.txt` `.json`

---

#### `POST /knowledge/ingest`
Ingest a document by URI (file path, URL, or GitLab wiki link). The appropriate connector is chosen automatically based on the URI.

**Request body:**
```json
{ "uri": "https://example.com/some-page" }
```

```bash
curl -X POST http://localhost:8000/api/v1/knowledge/ingest \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"uri": "https://gitlab.com/my-group/my-project/-/wikis/Setup"}'
```

---

#### `POST /knowledge/ingest-all`
Re-ingest every supported file found in `knowledge/sources/`. Already up-to-date files are skipped.

```bash
curl -X POST http://localhost:8000/api/v1/knowledge/ingest-all \
  -H "Authorization: Bearer <token>"
```

**Response:**
```json
{
  "ok": true,
  "data": {
    "ingested": [{ "id": "...", "title": "...", "source": "pdf", "chunks": 5, "version": 2 }],
    "errors":   [{ "file": "broken.pdf", "error": "Failed to parse" }]
  }
}
```

---

#### `POST /knowledge/{doc_id}/reingest`
Re-fetch and re-ingest a single document using its stored URI (useful when the source file has changed).

```bash
curl -X POST http://localhost:8000/api/v1/knowledge/abc123/reingest \
  -H "Authorization: Bearer <token>"
```

---

#### `DELETE /knowledge/{doc_id}`
Remove a document from the knowledge base. The original file is not deleted.

```bash
curl -X DELETE http://localhost:8000/api/v1/knowledge/abc123 \
  -H "Authorization: Bearer <token>"
```

```json
{ "ok": true, "data": { "deleted": "abc123", "title": "Leave Policy" } }
```

---

### Error responses

| HTTP status | When it happens |
|-------------|----------------|
| `400` | Bad request — invalid URI, unsupported file type, parse error |
| `401` | Missing or expired admin token |
| `404` | Document ID not found |
| `500` | Unexpected server error (check `logs/ekip.log`) |

```json
{ "ok": false, "data": null, "error": "Document abc123 not found." }
```

---

## 6. Troubleshooting

**Backend won't start — `ModuleNotFoundError`**  
Make sure your virtual environment is activated (`(.venv)` in the prompt) before running uvicorn.

**`uvicorn: command not found`**  
Activate the venv first, or run `python -m uvicorn app.main:app --reload` from the `backend/` directory.

**Frontend shows "Could not reach the backend"**  
The backend must be running on port 8000 before you open the UI. Check the backend terminal for errors.

**LLM returns generic template answers**  
The `stub` provider is active. Set `GEMINI_API_KEY` or `GROQ_API_KEY` in `backend/.env` and update `llm.provider` in `config/config.yaml`.

**No results returned for queries**  
The knowledge store is empty. Run `python scripts/seed.py` from the project root after adding files to `knowledge/sources/`, or use the Admin → Upload panel in the UI.

**Want to see which chunks were retrieved?**  
Set `logging.level: "DEBUG"` in `config/config.yaml`. Every query will log each retrieved chunk (rank, score, document, first 200 characters) to the console and to `logs/ekip.log`.
