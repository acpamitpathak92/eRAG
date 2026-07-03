# Enterprise Knowledge Intelligence Platform (EKIP) — Local-First

A grounded RAG platform that answers from your own knowledge sources, runs fully
local today, and swaps to enterprise infrastructure by configuration alone.

This repository currently contains the **backend spine**: the full query
pipeline wired end to end, ports at every genuine swap point, file + SQLite
persistence, and an offline demo path that needs no model download.

---

## What "never hallucinate" actually means here

That phrase isn't achievable as an absolute with any LLM. It is implemented as a
set of enforceable properties instead:

1. **Grounded-only generation.** The system prompt forbids outside knowledge and
   requires `INSUFFICIENT_CONTEXT` when the passages don't cover the question.
2. **Groundedness gate (CRAG).** The top retrieved chunk must share a minimum
   share of the query's terms or the system abstains — this catches off-topic
   chunks that merely score well.
3. **Confidence gate.** Below `answer.min_confidence` the system refuses rather
   than guesses, returning the configurable `refusal_text`.
4. **Precise citations.** Only the passages the answer marks with `[n]` are
   cited; an answer with no grounding falls back to the single best passage.

The offline `StubLLM` is *extractive* — it can only emit text drawn from
retrieved passages — so the no-hallucination property holds even before Qwen is
configured.

## Design decisions worth knowing

- **Ports only at real swap points** (LLM, embeddings, store, cache, retriever,
  reranker, connector). Logging and configuration are deliberately *not*
  abstracted — wrapping stdlib `logging` and `pydantic-settings` would be
  ceremony with no payoff.
- **Semantic cache is scope-keyed.** Cache hits require both a coarse intent
  signature match *and* cosine ≥ threshold, so surface-similar questions with
  opposite intent ("US→India" vs "India→US") don't collide. Any corpus change
  invalidates the cache.
- **CRAG rewrite is capped** (`crag.max_rewrites`, default 1) so a bad query
  can't spiral into latency/cost.
- **Ingestion is idempotent.** Connectors derive deterministic doc ids from the
  source URI; re-ingesting versions in place instead of duplicating.

## Run it

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export EKIP_CONFIG_PATH=../config/config.yaml
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for Swagger.

```bash
# ingest knowledge, then ask
curl -X POST localhost:8000/api/v1/knowledge/ingest  -H 'content-type: application/json'  -d '{"uri":"../knowledge/sources/llm.md"}'

curl -X POST localhost:8000/api/v1/chat -H 'content-type: application/json' -d '{"query":"best model for Chatbots?"}'
```

Run the contract tests: `python -m pytest tests/ -q`

## Use a real Qwen model

Install [Ollama](https://ollama.com), `ollama pull qwen2.5:7b-instruct`, then set
in `config/config.yaml` (or via env `EKIP_LLM__PROVIDER=qwen`):

```yaml
llm:
  provider: qwen
```

Nothing else changes — the container rewires by config, and degrades back to the
stub if the endpoint is unreachable.

## Use Gemini 2.5 Flash

Two files, clean separation of secret and non-secret:

1. **Non-secret params** live in their own editable file, `config/providers/gemini.yaml`
   (model, base_url, timeouts, max tokens). Edit freely; safe to commit.
2. **The API key** lives only in `.env` as `GEMINI_API_KEY` — never in YAML.

```bash
# .env
EKIP_LLM__PROVIDER=gemini
GEMINI_API_KEY=your-key-from-google-ai-studio
```

```yaml
# config/providers/gemini.yaml
model: "gemini-2.5-flash"
base_url: "https://generativelanguage.googleapis.com/v1beta"
timeout_seconds: 60
max_output_tokens: 1024
```

Any YAML dropped into `config/providers/` is auto-merged under a section named
after the file, so adding the next provider (groq, anthropic) is just a new file
plus a branch in the container's LLM factory. If the key is missing or the call
fails, the system logs a warning and falls back to the offline stub — the demo
never hard-breaks. `GET /api/v1/config` reports both `llm_configured` and the
`llm_active` implementation so a silent fallback is visible.

Generation temperature is shared across providers and lives in
`config.yaml -> llm.temperature`, not in the per-provider files.

## Configuration precedence

`environment (EKIP_*) > config.yaml + providers/*.yaml > field defaults`.
Environment variables genuinely override YAML (enforced via a custom settings
source), so `.env` is the right place for per-environment and secret values.

## Layout

```
backend/app/
  domain/        models.py (vocabulary) · ports.py (interfaces)
  application/   pipeline.py (orchestrator) · ingestion.py · chunking.py
  infrastructure/ llm/ embeddings/ cache/ store/ retrieval/ connectors/
  api/v1/        routes.py · schemas.py
  config.py      typed settings
  container.py   composition root — the only place concretes are named
  main.py        FastAPI factory
config/          config.yaml · providers/gemini.yaml (per-provider, editable)
knowledge/       seeded sources + versioned doc store (runtime)
```

## What is stubbed vs real

| Concern              | Today (local/offline)              | Swap target            |
|----------------------|------------------------------------|------------------------|
| LLM                  | StubLLM (extractive) · Qwen / Gemini opt-in | OpenAI / Anthropic |
| Embeddings           | HashEmbedder (offline)             | sentence-transformers  |
| Cache                | SQLiteSemanticCache                | RedisCache             |
| Store                | FileKnowledgeStore (versioned)     | PostgresKnowledgeStore |
| Retrieval            | BM25 + vector hybrid               | Azure AI Search        |
| Reranker             | LexicalReranker                    | cross-encoder          |
| Connectors           | markdown / txt / json              | PDF, URL, SharePoint…  |

The hash embedder is intentionally weak; retrieval quality jumps once real
embeddings are configured. The lexical reranker compensates by weighting term
coverage equally with the embedding score.

## Not yet built (next slices)

- React/Vite/TS frontend (chat, knowledge, config, logs, stats)
- Knowledge-evolution approval workflow (proposals → human gate → publish)
- PDF / URL connectors
- Structured per-request logging with request-id + stage timings to rolling files
- sentence-transformers embedding provider
