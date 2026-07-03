# EKIP — Complete Architectural Reference

> Written for a software engineer becoming an AI Architect. Every technical term is explained before it is used. Read this in order — each phase builds on the last.

---

## Phase 1 — Technologies Used

Before you can understand *why* EKIP is built the way it is, you need to understand the building blocks it chose — and, just as importantly, the ones it deliberately did not choose.

---

### Backend

#### FastAPI
**What it is:** A modern Python web framework for building HTTP APIs. It uses Python type hints to automatically validate request bodies, generate documentation, and produce clear error messages.

**Why used here:** EKIP exposes its intelligence as a REST API — `/chat`, `/knowledge/ingest`, `/knowledge/upload`. FastAPI was chosen over Flask because it gives you automatic request validation via Pydantic (see below) at zero extra cost, and because it is ASGI-native, meaning it can handle async I/O efficiently. Its auto-generated Swagger UI at `/docs` means you can test every endpoint immediately without writing a frontend.

**Trade-offs:**
- ✅ Automatic request/response validation
- ✅ Auto-generated interactive documentation
- ✅ First-class async support
- ❌ Slightly more boilerplate than Flask for very simple APIs
- ❌ Team must understand Python type hints to use it well

**Alternatives:** Flask (simpler, sync-only), Django REST Framework (heavier, more batteries-included), Litestar (newer, similar to FastAPI).

---

#### Pydantic
**What it is:** A Python library that uses type annotations to validate and parse data. You declare a class with typed fields; Pydantic ensures any data you feed it matches those types — at runtime, not just during static analysis.

**Why used here:** EKIP's entire domain is expressed as Pydantic models (`KnowledgeDocument`, `Chunk`, `Answer`, `QueryAnalysis`). This means every piece of data flowing through the system is validated at its boundaries. A `confidence` field declared as `float` can never accidentally be a string. An `Answer` with missing `query_id` raises an error immediately, not silently later.

**Trade-offs:**
- ✅ Eliminates a whole class of runtime bugs
- ✅ Self-documenting data shapes
- ✅ JSON serialisation/deserialisation built-in
- ❌ Small performance cost vs plain dicts (negligible for this use-case)
- ❌ Learning curve for complex nested models

**Alternatives:** Dataclasses (no validation), attrs (similar, less integrated with FastAPI), marshmallow (older, more verbose).

---

#### pydantic-settings
**What it is:** A Pydantic extension for loading configuration from environment variables and `.env` files into typed Python objects.

**Why used here:** EKIP has a sophisticated configuration system — YAML files, environment variable overrides, per-provider secrets. `pydantic-settings` handles the merging of all these sources into one typed `Settings` object. The precedence rule (env > YAML > defaults) is enforced structurally, not by hand.

---

#### PyYAML
**What it is:** A library to parse YAML files into Python dictionaries.

**Why used here:** Human-readable configuration. `config/config.yaml` stores all tunables (chunk size, retrieval weights, thresholds, LLM settings). YAML was chosen over JSON because it supports comments and is friendlier to edit by hand.

---

#### rank-bm25
**What it is:** A Python implementation of BM25 (Best Match 25), a classical information retrieval algorithm that scores documents by term frequency and inverse document frequency.

**Why used here:** BM25 is the workhorse of lexical (keyword-based) search. It reliably finds chunks that share exact words with the query. When someone asks "what is the annual leave policy", BM25 trivially finds chunks containing "annual leave policy" — no embedding model needed.

**Trade-offs:**
- ✅ No GPU, no model download, zero latency to load
- ✅ Excellent for exact-term matches, product codes, error numbers
- ❌ Misses paraphrase — "time off" does not match "leave"
- ❌ IDF can go negative in tiny corpora (EKIP works around this explicitly)

**Alternatives:** Whoosh (pure Python, more features), Elasticsearch (production-grade, heavy infra), Tantivy (Rust-based, very fast).

---

#### NumPy
**What it is:** The foundational numerical computing library for Python. Provides multi-dimensional arrays and linear algebra operations.

**Why used here:** Vector retrieval requires computing cosine similarity between the query embedding and every stored chunk embedding. NumPy's matrix multiplication (`matrix @ query_vector`) does this in a single vectorised operation — orders of magnitude faster than a Python loop.

**Trade-offs:**
- ✅ Ubiquitous, well-maintained, very fast for dense arrays
- ❌ In-memory only — the entire embedding matrix must fit in RAM
- ❌ Not designed for approximate nearest-neighbour search at billion scale

**Alternatives:** Faiss (Facebook's ANN library, GPU-accelerated), Annoy (Spotify, tree-based ANN), Qdrant/Pinecone/Weaviate (dedicated vector databases with persistence).

---

#### pypdf
**What it is:** A pure-Python PDF reading library. Extracts text from PDF files without any external binary dependencies.

**Why used here:** PDFs are the most common enterprise document format. `pypdf` lets the system ingest them with one pip install. It handles text-layer PDFs well; scanned image-only PDFs require OCR (out of scope here).

**Trade-offs:**
- ✅ No system dependencies, works everywhere Python runs
- ❌ Weak on complex layouts (multi-column, tables)
- ❌ Cannot OCR scanned PDFs

**Alternatives:** pdfminer.six (more granular), pymupdf/fitz (faster, C-backed), AWS Textract (cloud OCR).

---

#### stdlib urllib + hashlib + secrets + sqlite3
**What they are:** Python's built-in standard library modules for HTTP, hashing, cryptography, and database access respectively.

**Why used here:** EKIP makes external API calls to Gemini, Groq, GitLab, SharePoint, and Microsoft Graph without importing any vendor SDK. This was a deliberate design choice: every integration is readable in one file (~40 lines), has zero transitive dependencies, and cannot be broken by an upstream SDK version change. The tradeoff is more verbose code; the payoff is radical simplicity and auditability.

---

#### Uvicorn
**What it is:** A lightning-fast ASGI (Asynchronous Server Gateway Interface) server for Python.

**Why used here:** FastAPI is an ASGI framework; it requires an ASGI server. Uvicorn is the de-facto standard. `--reload` mode watches for file changes during development and restarts automatically.

---

### Frontend

#### React + Vite + TypeScript
**What they are:** React is the industry-standard UI library; Vite is a blazing-fast build tool and dev server; TypeScript adds static types to JavaScript.

**Why used here:** The frontend is a real-time chat interface — message list, streaming-ready composer, collapsible sources, live knowledge management. React's component model makes each of these independently composable. TypeScript ensures the API response shape (`ChatAnswer`, `KnowledgeDoc`) is checked at compile time, so a backend field rename breaks the build rather than silently doing the wrong thing at runtime.

**Trade-offs:**
- ✅ Mature ecosystem, excellent developer tooling
- ✅ TypeScript catches API contract violations at build time
- ❌ 350KB bundle (compressed: 110KB) — acceptable for an internal tool
- ❌ Requires Node.js for the build pipeline

---

#### react-markdown + remark-gfm
**What they are:** `react-markdown` renders Markdown text as React components; `remark-gfm` adds GitHub Flavoured Markdown support (tables, strikethrough, task lists).

**Why used here:** LLMs return answers in Markdown — `**bold**`, `## headings`, tables, code blocks. Without rendering, the user sees raw markup. With these two libraries, a Gemini response that returns a comparison table renders as an actual formatted table in the browser.

---

### External Services / LLM Providers

#### Google Gemini (via REST API)
The primary production LLM. `gemini-2.5-flash` is fast and multimodal; `gemini-2.5-pro` is slower but more capable for complex reasoning. Free-tier rate limits apply; pay-as-you-go tier removes data training rights.

#### Groq (via OpenAI-compatible API)
Groq runs open-source models (Llama 3.3, Mixtral, Gemma) on custom LPU hardware. Very fast inference, generous free tier. Used when you want open-source weights or Gemini is unavailable.

#### Qwen via Ollama (local)
Fully local inference. Nothing leaves your machine. Requires downloading a model (~4GB+). Used for air-gapped environments or maximum privacy.

#### StubLLM (built-in)
An extractive "fake LLM" that picks the best-matching line from retrieved passages. No model, no network. Cannot hallucinate by construction. Used for offline CI, testing, and demos without any key.

---

## Phase 2 — RAG Concepts & Architecture

> **What is RAG?** Retrieval-Augmented Generation. Instead of asking a language model to answer from its training data (which may be outdated, wrong, or hallucinated), you first retrieve relevant text from your own documents, then ask the LLM to answer *using only those retrieved passages*. The LLM becomes a reading-comprehension engine, not a memory bank.

---

### Concept 1: Document Chunking

**What it is:** Splitting a long document into smaller, overlapping pieces before storage.

**Why it exists:** Two problems make chunking necessary:
1. LLMs have a context window limit (how much text they can read at once). Stuffing an entire 200-page PDF into a prompt is impossible.
2. Retrieval works better on focused paragraphs than entire documents — if you ask "what is the sick leave policy", you don't want to retrieve a 50-page HR manual; you want the two paragraphs about sick leave.

**The problem it solves:** Makes large documents searchable at paragraph granularity.

**EKIP's implementation:** Paragraph-aware windowing. Text is split on blank lines (paragraph boundaries). Paragraphs are greedily packed into windows until the next paragraph would exceed `chunk_size` (800 characters). Only when a single paragraph exceeds 800 characters does it fall back to character-level slicing with a 120-character overlap.

**Benefits:**
- Paragraph boundaries are preserved — sentences are never cut mid-thought
- Deterministic — same file always produces the same chunks
- No dependency (pure string operations)

**Trade-offs:**
- 800 characters ≠ 800 tokens (LLMs count tokens, not characters). A chunk of complex technical text might be significantly more tokens than a chunk of simple prose.
- No semantic awareness — if two semantically related paragraphs are separated by an unrelated one, they end up in different chunks.

**Production considerations:** Replace with token-aware chunking using the target LLM's tokeniser. Consider semantic chunking (split when topic changes, not just on blank lines).

**Alternatives:**
- Fixed-size token chunking (most common in production)
- Semantic chunking (split on topic boundaries, slower)
- Recursive character splitting (LangChain's default)
- Sentence-window chunking (embed by sentence, retrieve surrounding context)

---

### Concept 2: Embeddings

**What it is:** Converting text into a list of numbers (a vector) that captures its meaning. Two semantically similar pieces of text — "I need time off" and "employee vacation request" — should produce vectors that are mathematically close to each other even though they share no words.

**Why it exists:** Keyword search fails when the user's words don't match the document's words. Embeddings allow semantic matching — finding relevance by meaning rather than literal terms.

**EKIP's implementation — HashEmbedder:** A deliberately weak offline embedder. It applies the hashing trick: for each token in the text, an MD5 hash determines which dimension of a 256-vector to increment. The result is then L2-normalised. This is essentially a bag-of-words with hash collisions — it captures token presence, not meaning.

**Why a weak embedder was chosen:**
- Zero model download, zero network call, zero GPU
- Lets the entire system run with `pip install` and nothing else
- The configuration already has `sentence_transformers` as the swap target

**Production gap:** Replace HashEmbedder with `sentence-transformers` (`BAAI/bge-small-en-v1.5` is already configured). The quality jump in retrieval will be dramatic.

**Trade-offs of real embeddings:**
- ✅ Semantic matching, handles paraphrase, multilingual capability
- ❌ 200–400MB model download, slower ingestion, requires CPU/GPU

**Alternatives:**
- OpenAI text-embedding-3-small (API, excellent quality)
- Cohere embed-v3 (multilingual focus)
- Google Gecko (matches Gemini's understanding)
- sentence-transformers (local, many model choices)

---

### Concept 3: Vector Retrieval

**What it is:** Given a query embedding, find the stored chunk embeddings that are most mathematically similar. The standard measure is cosine similarity — the cosine of the angle between two vectors. If the angle is 0°, the vectors point in the same direction (identical meaning). If 90°, they are orthogonal (unrelated).

**EKIP's implementation:** `VectorRetriever` normalises all chunk embeddings into a matrix at construction time. At query time, it normalises the query embedding and performs a single matrix multiplication (`matrix @ query`), giving cosine similarities for all chunks simultaneously. The top-K results are returned.

**Benefits:** Catches semantic matches that keyword search misses.

**Trade-offs:**
- With HashEmbedder: almost no semantic benefit (hash similarity ≈ token overlap)
- With a real model: excellent semantic matching but slower ingestion

---

### Concept 4: BM25 Retrieval (Lexical Search)

**What it is:** A classical ranking algorithm. For a given query, it scores each document based on how often query terms appear in it (term frequency, TF) adjusted by how rare those terms are across all documents (inverse document frequency, IDF). Rare terms shared between query and document are strong signals.

**EKIP's implementation:** `BM25Retriever` builds a BM25Okapi index over all chunk texts at construction. At query time, it calls `get_scores()`, then applies a small-corpus correction (IDF goes negative when a term appears in most of a tiny corpus, so scores are min-max normalised and the best hit is floored at 0.5).

**Benefits:** Excellent for exact term matching — product names, error codes, policy numbers.

**Trade-offs:** Misses paraphrase entirely. "Annual leave" does not match "vacation days".

---

### Concept 5: Hybrid Retrieval

**What it is:** Running both BM25 and vector retrieval independently, then combining their scores. A chunk that scores well on *either* signal surfaces; a chunk that scores well on *both* ranks highest.

**EKIP's implementation:** `HybridRetriever` runs BM25 and vector retrieval over a pool twice as large as `top_k`. It merges results: for chunks found by both retrievers, scores are added `(bm25_weight × bm25_score) + (vector_weight × vector_score)`. Default weights: 40% BM25, 60% vector.

**Why this matters:** Neither retriever alone is reliable here:
- BM25 alone misses paraphrase
- Vector alone (with HashEmbedder) is noisy
- Together, they compensate for each other's blind spots

**Production considerations:** With a real embedding model, consider increasing `vector_weight` to 0.7–0.8. With a large, terminology-heavy corpus, consider increasing `bm25_weight`.

**Alternatives:**
- Reciprocal Rank Fusion (RRF) — rank-based fusion, less sensitive to score scale differences
- Cross-encoder reranking only (retrieve many with BM25, rerank with a neural cross-encoder)

---

### Concept 6: Reranking

**What it is:** A second-pass scoring step that takes the top-K retrieval candidates and re-scores them with a more expensive, more accurate model. The intuition: retrieval is fast but rough; reranking is slower but more precise.

**EKIP's implementation:** `LexicalReranker` blends the retrieval score with a coverage score. Coverage = fraction of meaningful query terms that literally appear in the chunk. The blended score is `0.5 × retrieval_score + 0.5 × coverage`. Critically, this blended score is written back to `RetrievedChunk.score` — it becomes the authoritative score read by every downstream gate.

**Why lexical coverage and not a cross-encoder:**
- Zero additional dependency
- Compensates specifically for HashEmbedder's weakness
- A cross-encoder would be far more accurate but requires a 400MB+ model

**Production gap:** Swap `LexicalReranker` with a cross-encoder like `cross-encoder/ms-marco-MiniLM-L-6-v2`. The interface (`IReranker`) stays identical.

---

### Concept 7: CRAG — Corrective RAG

**What it is:** An architectural pattern that checks whether the retrieved passages actually support the query before asking the LLM to generate. If support is insufficient, it rewrites the query and retrieves again. If still insufficient after the allowed retries, it abstains.

**The problem it solves:** Standard RAG assumes retrieval works well. When it doesn't — when the query uses different vocabulary from the documents, or the topic simply isn't in the knowledge base — the LLM gets irrelevant passages and hallucinates a plausible-sounding but wrong answer. CRAG intercepts this.

**EKIP's implementation:**
1. After retrieval and reranking, `support = ranked[0].score` (the top chunk's blended score).
2. If `support < min_support_score` (0.35), the query is rewritten (stopwords stripped, keyword-only) and retrieval runs again. Capped at 1 rewrite.
3. After the final retrieval, a groundedness check runs: what fraction of meaningful query terms appear in the top chunk? If below `min_groundedness` (0.30), abstain immediately — the chunk is off-topic.
4. If `support < abstain_score` (0.20) after the retry, abstain.

**Benefits:**
- Prevents the most common failure mode of RAG: confidently wrong answers
- Cheap — the rewrite is deterministic (no LLM call)

**Trade-offs:**
- The deterministic rewrite is crude — "How many annual leave days do full-time employees get?" becomes "annual days full-time employees" — which sometimes hurts, sometimes helps
- `min_support_score` and `abstain_score` are thresholds that require tuning per corpus

**Production considerations:** Replace the deterministic rewrite with an LLM call that paraphrases the query. Monitor what fraction of queries trigger the CRAG rewrite path — a high rate suggests either your thresholds are wrong or your knowledge base has gaps.

**Alternatives:**
- Self-RAG (the LLM decides when to retrieve and whether the result is useful — requires a fine-tuned model)
- Adaptive RAG (classifies query complexity first, uses different strategies for different classes)

---

### Concept 8: Semantic Caching

**What it is:** Storing previous question-answer pairs and reusing them when a new question is semantically similar. Two questions can be worded differently but mean the same thing — both should get the same cached answer without paying for retrieval + LLM generation twice.

**EKIP's implementation:** `SQLiteSemanticCache` requires *two* conditions for a cache hit:
1. **Scope match:** A sorted, deduplicated string of the query's first 12 meaningful content words must match exactly. This prevents intent-flipped questions ("US to India" vs "India to US") from colliding even when their embeddings are close.
2. **Cosine similarity ≥ 0.92:** The query embedding must be very similar to a stored question embedding, within the same scope.

Cache entries have a 24-hour TTL. Any ingestion that actually changes the corpus calls `invalidate_all()` — the whole cache is wiped, not just related entries (conservative but always correct).

**Benefits:**
- Dramatically reduces LLM API costs for common/repeated questions
- Sub-millisecond response for cache hits vs 2+ seconds for fresh answers

**Trade-offs:**
- 0.92 threshold is conservative — very slightly different phrasings will miss the cache
- Full invalidation on any corpus change is too aggressive (a new document invalidates answers about unrelated old documents)

**Production considerations:** Move from SQLite to Redis for multi-instance deployments. Implement partial invalidation (only invalidate answers that cite the changed document). Use the LLM provider's embedding model for the cache similarity check, not HashEmbedder.

---

### Concept 9: Grounded Generation

**What it is:** Constraining the LLM to answer *only* from the provided retrieved passages, never from its training data. The system prompt is the enforcement mechanism.

**EKIP's implementation:**
```
You are an enterprise knowledge assistant. Answer ONLY using the numbered
context passages provided. If the context does not contain the answer, reply
exactly: INSUFFICIENT_CONTEXT. Never use outside knowledge. Cite the passages
you used by their [n] markers.
```

Three structural properties enforce this:
1. The system prompt forbids outside knowledge
2. If the LLM returns `INSUFFICIENT_CONTEXT`, the pipeline abstains
3. The confidence gate (`min_confidence`) further blocks low-support answers

**Why this matters:** Without grounding, a RAG system is just an LLM with some extra context. It will blend retrieved facts with training data in unpredictable ways. With grounding, the only possible hallucination is misquoting the retrieved passages — a much narrower failure mode.

---

### Concept 10: Citation Parsing

**What it is:** Extracting which passages the LLM actually used in its answer, and linking them back to source documents.

**EKIP's implementation:** The prompt numbers each passage `[1]`, `[2]`, etc. The LLM is instructed to cite them inline. After generation, `_parse_citations()` uses `re.findall(r"\[(\d+)\]", text)` to find cited passage numbers, then maps them back to `RetrievedChunk` objects. These become the `citations` field in the `Answer` — linked to document titles and URIs.

**Benefits:** Users can verify every claim by clicking through to the source. "Trust but verify" becomes literal.

---

### Concept 11: Query Understanding

**What it is:** Analysing the user's question before retrieval to extract its intent, key topics, and optimal retrieval strategy.

**EKIP's implementation:** `QueryUnderstanding.analyze()` does four things:
1. **Intent classification:** Pattern-matching to identify question type (factual, procedural, comparative, listing, explanatory, definitional, analytical, structural).
2. **Entity/topic extraction:** Removes stopwords and structural query words; what remains are the actual domain topics.
3. **Query expansion:** Adds domain-specific synonyms (e.g., "leave" → also search "vacation", "annual leave") to improve BM25 recall.
4. **Compound query decomposition:** If the user asks about multiple topics (using newlines or capital-letter boundaries), splits into sub-queries for per-topic retrieval.

The extracted `answer_hint` is injected into the LLM prompt to shape the response format — a factual question gets "give the specific number directly"; a comparative question gets "compare in a structured way then conclude".

---

### Concept 12: Multi-Topic Retrieval

**What it is:** When a question covers multiple independent topics, running separate retrieval for each topic and merging results.

**Why it matters:** A single hybrid retrieval run against "HTTP 429 errors, malformed JSON, non-deterministic output" dilutes BM25 scores across three very different vocabularies. Each topic finds only fragments of its relevant chunks. Splitting into sub-queries ("HTTP 429 errors", "malformed JSON", "non-deterministic output") means each sub-query retrieves its own best chunks, and the merged result covers all three topics with proper depth.

---

### Concept 13: Abstention

**What it is:** Refusing to answer rather than generating a low-confidence or unsupported response.

**EKIP's abstention gates:**
1. **Ambiguity gate:** Too few content words → ask for clarification
2. **Support gate:** Top chunk score below threshold after CRAG rewrite → refuse
3. **Groundedness gate:** Query terms poorly represented in top chunk → refuse
4. **INSUFFICIENT_CONTEXT gate:** LLM itself says context doesn't cover the question → refuse
5. **Confidence gate:** Final score below `min_confidence` → refuse

Each gate fires at the cheapest point possible: ambiguity before retrieval (free), groundedness before LLM call (cheap), INSUFFICIENT_CONTEXT after LLM call (expensive but catches cases the other gates miss).

---

## Phase 3 — High-Level Architecture

EKIP has two major flows: **ingestion** (loading knowledge) and **querying** (answering questions).

### Ingestion Flow

```
Source (file, URL, SharePoint, GitLab wiki)
    │
    ▼  Connector (can_handle? → load())
KnowledgeDocument (normalised, cleaned text + metadata)
    │
    ▼  Chunker (paragraph-aware windowing)
[Chunk, Chunk, Chunk, ...]  (800-char pieces)
    │
    ▼  Embedder (HashEmbedder or sentence-transformers)
Each Chunk gets an embedding: list[float]
    │
    ▼  FileKnowledgeStore.upsert()
knowledge/docs/<sha1-of-uri>/v<n>.json
    │
    ▼  SemanticCache.invalidate_all()
All cached answers are cleared (corpus has changed)
```

Every connector normalises its source into the same `KnowledgeDocument` shape. Everything downstream is connector-agnostic — the pipeline doesn't care whether the document came from a PDF or a SharePoint wiki.

### Query Flow

```
User question (raw text)
    │
    ▼  QueryUnderstanding.analyze(raw, normalized)
    │  → intent type, key entities, expanded query, sub-queries, answer hint
    │
    ▼  normalize() → lowercase, collapse whitespace
    │
    ▼  Embedder.embed([normalized_query]) → query_embedding
    │
    ▼  SemanticCache.lookup(query_embedding, scope)
    │  ┌── HIT → return cached Answer immediately (sub-ms)
    │  └── MISS → continue
    │
    ▼  Ambiguity gate → fewer than 2 content words?
    │  ┌── YES → return clarification request
    │  └── NO → continue
    │
    ▼  Build retriever (BM25 + Vector + Hybrid, fresh each call)
    │
    ▼  Multi-topic or single retrieval
    │  → top_k candidates per sub-query, merged by max score
    │
    ▼  LexicalReranker.rerank() → top_n blended chunks
    │
    ▼  CRAG: support < min_support_score?
    │  ┌── YES → rewrite query, retrieve again (max 1 retry)
    │  └── NO → continue
    │
    ▼  Groundedness gate → query terms in top chunk?
    │  ┌── FAIL → abstain
    │  └── PASS → continue
    │
    ▼  build_prompt(question, passages, answer_hint)
    │
    ▼  LLM.generate(system_prompt, prompt, temperature)  ← the expensive step (~2s)
    │
    ▼  "INSUFFICIENT_CONTEXT" in response?
    │  ┌── YES → abstain
    │  └── NO → continue
    │
    ▼  Confidence gate → score < min_confidence?
    │  ┌── YES → abstain
    │  └── NO → continue
    │
    ▼  _parse_citations() → map [n] back to source documents
    │
    ▼  SemanticCache.store(question, embedding, scope, answer)
    │
    ▼  Return Answer(text, confidence, citations, sources, timings_ms)
```

### Why this sequence?

The pipeline is ordered by **cost**, cheapest first. Cache check (0.3ms) eliminates most repeat questions before anything else runs. Ambiguity gate (microseconds) eliminates obviously malformed queries. Groundedness gate (milliseconds) eliminates off-topic retrievals before paying for an LLM call (~2000ms). This means a well-warmed cache serves most production traffic at near-zero compute cost, and the expensive LLM call only fires when truly necessary.

---

## Phase 4 — Repository Structure

```
ekip/
├── backend/
│   ├── app/
│   │   ├── constants.py        ← Single source of truth for magic values
│   │   ├── auth.py             ← In-memory admin token management
│   │   ├── config.py           ← Typed settings, YAML+env loading
│   │   ├── container.py        ← Composition root — wires everything together
│   │   ├── main.py             ← FastAPI factory, CORS, logging
│   │   ├── domain/
│   │   │   ├── models.py       ← Data vocabulary (Pydantic models)
│   │   │   └── ports.py        ← Interfaces (Protocols) for swap points
│   │   ├── application/
│   │   │   ├── pipeline.py     ← Query orchestration (the brain)
│   │   │   ├── ingestion.py    ← Ingest pipeline (connector→chunk→embed→store)
│   │   │   ├── chunking.py     ← Paragraph-aware text chunking
│   │   │   └── query_understanding.py ← Intent, entities, expansion
│   │   ├── infrastructure/
│   │   │   ├── embeddings/     ← HashEmbedder (IEmbeddingProvider)
│   │   │   ├── retrieval/      ← BM25, Vector, Hybrid, LexicalReranker
│   │   │   ├── llm/            ← Stub, Gemini, Groq, Qwen + grounded prompt
│   │   │   ├── cache/          ← SQLiteSemanticCache (ISemanticCache)
│   │   │   ├── store/          ← FileKnowledgeStore (IKnowledgeStore)
│   │   │   └── connectors/     ← Markdown, TXT, JSON, PDF, URL, SharePoint, GitLab
│   │   └── api/
│   │       └── v1/
│   │           ├── routes.py   ← HTTP endpoints
│   │           └── schemas.py  ← Request/response contracts
│   ├── tests/
│   │   ├── test_pipeline.py    ← 4 behavioural contract tests
│   │   └── test_gemini.py      ← Graceful fallback test
│   └── requirements.txt
├── config/
│   ├── config.yaml             ← All tunables
│   └── providers/
│       ├── gemini.yaml         ← Non-secret Gemini params
│       ├── groq.yaml           ← Non-secret Groq params
│       ├── sharepoint.yaml     ← Non-secret SharePoint params
│       └── gitlab.yaml         ← Non-secret GitLab params
├── knowledge/
│   ├── sources/                ← Your documents live here
│   └── docs/                   ← Runtime versioned document store (generated)
├── frontend/
│   └── src/
│       ├── api.ts              ← Typed fetch client + auth token management
│       ├── types.ts            ← Chat message union type
│       ├── constants.ts        ← Shared frontend constants
│       ├── App.tsx             ← Root — header, sidebar, chat panel
│       ├── hooks/
│       │   └── useAdminGate.ts ← Credential gate for admin actions
│       └── components/
│           ├── ChatPanel.tsx   ← Message list, textarea composer
│           ├── MessageBubble.tsx ← Single message (user/assistant/error)
│           ├── AnswerCard.tsx  ← Full answer with badges, sources, timings
│           ├── MarkdownText.tsx ← Markdown renderer
│           ├── Sidebar.tsx     ← Knowledge base management
│           ├── AdminAuthModal.tsx ← Credential popup
│           └── HelpModal.tsx   ← Non-technical help guide
├── scripts/
│   └── seed.py                 ← Ingest all files in knowledge/sources/
├── ARCHITECTURE.md             ← You are here
└── READING_GUIDE.md            ← How to navigate the code
```

### The Layered Architecture

The backend follows a classic **Ports and Adapters** (Hexagonal) architecture:

```
┌────────────────────────────────────────────┐
│  API Layer (routes.py, schemas.py)         │  ← HTTP in/out
├────────────────────────────────────────────┤
│  Application Layer (pipeline.py, ingestion)│  ← Business logic
├────────────────────────────────────────────┤
│  Domain Layer (models.py, ports.py)        │  ← Vocabulary + interfaces
├────────────────────────────────────────────┤
│  Infrastructure Layer                      │  ← Concrete implementations
│  (LLMs, store, cache, retrieval, connectors│
└────────────────────────────────────────────┘
```

**Domain** has no external imports — it only uses Python stdlib and Pydantic. It defines the language the system speaks (`KnowledgeDocument`, `Answer`, etc.) and the contracts that infrastructure must satisfy (`IKnowledgeStore`, `ILLMProvider`, etc.).

**Application** depends only on Domain. It orchestrates without knowing which LLM or which database.

**Infrastructure** depends on Domain (for types) but knows nothing about Application. Adding a new LLM provider means adding one file in `infrastructure/llm/` and registering it in `container.py` — zero changes to pipeline logic.

**API** depends on Application and Domain. It translates HTTP requests into domain calls and domain objects into HTTP responses.

**Container** (`container.py`) is the *only* place that names concrete classes. It reads `Settings`, decides which implementations to use, and wires them together. This is called the **Composition Root** pattern — all configuration-driven decisions live in one place.

---

## Phase 5 — Code Walkthrough

### `app/constants.py`

**Responsibility:** Single source of truth for every value that was previously defined independently across 6+ files. Regex patterns, stop-word sets, threshold defaults, sentinel strings, URL constants.

**Key constants:**
- `TOKEN_PATTERN = re.compile(r"[a-z0-9]+")` — used by 6 modules for tokenisation
- `STOP_WORDS_PIPELINE / _RERANK / _QU` — three distinct stop-word sets with different purposes
- `INSUFFICIENT_CONTEXT = "INSUFFICIENT_CONTEXT"` — the sentinel the LLM returns when it cannot answer, checked in pipeline
- `BM25_FLOOR_SCORE = 0.5` — the minimum normalised score for the single best BM25 hit
- `RERANK_SCORE_WEIGHT / RERANK_COVERAGE_WEIGHT = 0.5` — configurable blending weights

**Design pattern:** Avoids the "magic number" and "magic string" anti-patterns. When you see `INSUFFICIENT_CONTEXT` in the pipeline, you immediately know there is one canonical definition.

---

### `app/domain/models.py`

**Responsibility:** Defines every noun the system speaks. No business logic, no imports beyond stdlib and Pydantic.

**Key models:**
- `KnowledgeDocument` — the normalised representation of any ingested source, regardless of connector. Contains `id`, `uri`, `title`, `text`, `version`, `content_hash`, `chunks`.
- `Chunk` — a piece of a document with its `text`, `ordinal`, and `embedding`.
- `RetrievedChunk` — a `Chunk` plus its retrieval `score`, `doc_title`, `doc_uri`. This flows through retrieval → reranking → CRAG → generation.
- `QueryAnalysis` — the result of query understanding: `question_type`, `key_entities`, `expanded_query`, `sub_queries`, `answer_hint`, `extra_chunks`.
- `Answer` — everything returned to the client: `text`, `confidence`, `citations`, `retrieved`, `cache_hit`, `abstained`, `clarification_needed`, `question_type`, `timings_ms`.

**Design pattern:** **Domain-Driven Design** — the business vocabulary is isolated from all infrastructure concerns. This means you can read `models.py` and understand the entire problem domain without knowing anything about FastAPI, SQLite, or embeddings.

---

### `app/domain/ports.py`

**Responsibility:** Defines the *interfaces* (Protocols) that infrastructure must implement. No concrete classes.

**Why Protocols over ABC:** Python's `Protocol` (structural typing) means a class satisfies an interface simply by having the right methods — no inheritance required. `StubLLM`, `GeminiLLM`, and `GroqLLM` all satisfy `ILLMProvider` by having a `generate()` method, without ever importing `ports.py`.

**Key ports:**
- `ILLMProvider` — `generate(system, prompt, temperature) → str`
- `IEmbeddingProvider` — `embed(texts) → list[list[float]]`
- `IKnowledgeStore` — `upsert`, `get`, `delete`, `all_chunks`, `all_documents`
- `ISemanticCache` — `lookup`, `store`, `invalidate_all`
- `IRetriever` — `retrieve(query, query_embedding, top_k) → list[RetrievedChunk]`
- `IReranker` — `rerank(query, candidates, top_n) → list[RetrievedChunk]`
- `IConnector` — `can_handle(uri) → bool`, `load(uri) → list[KnowledgeDocument]`

---

### `app/config.py`

**Responsibility:** Typed configuration loaded from YAML + environment variables. The *only* place tunables are read.

**Key mechanism:** A custom `_YamlSource` is registered as a Pydantic settings source, ordered below environment variables. This enforces `env > YAML > defaults` without any custom parsing code.

**`_anchor_paths()`:** Resolves relative paths (`store.root`, `cache.path`, `logging.dir`) against the project root discovered from config.yaml's location. Without this, restarting uvicorn from a different working directory would silently point at an empty store.

**`_load_dotenv()`:** Loads `.env` using `os.environ.setdefault` — real environment variables always win over `.env` values.

---

### `app/container.py`

**Responsibility:** The composition root. Reads settings; builds every concrete object; wires them together. The *only* file that imports concrete infrastructure classes.

**`_build_llm()`** — implements the **provider cascade**:
```python
providers = settings.llm.providers or [settings.llm.provider]
for provider in providers:
    try:
        return self._init_provider(provider)
    except Exception as exc:
        log.warning("Provider '%s' failed (%s); trying next.", provider, exc)
return StubLLM()
```

This means: configure `providers: ["gemini", "groq", "stub"]` and the system tries Gemini; if the API key is missing, tries Groq; if that key is also missing, falls back to the offline stub. `GET /api/v1/config` always reports both `llm_configured` (what you asked for) and `llm_active` (what actually started).

**`@lru_cache` on `get_container()`:** The container is a singleton per process. This means all requests share the same in-memory store, cache, and embedder. A process restart re-loads from disk.

---

### `app/application/chunking.py`

**Responsibility:** The `chunk_text()` function. Paragraph-aware windowing.

**Algorithm:**
1. Split on `\n\n` (blank lines → paragraph boundaries).
2. For each paragraph: if it fits in the current buffer (len(buf) + len(para) ≤ chunk_size), add it. Otherwise, flush buffer as a chunk and start fresh.
3. If a paragraph alone exceeds chunk_size, fall back to fixed-size slicing with `overlap` characters of repeat at each boundary.

**Why deterministic matters:** The `content_hash` idempotency check in ingestion depends on chunks always being the same for the same input. If chunking were non-deterministic (random splits), every re-ingest would look like new content.

---

### `app/application/query_understanding.py`

**Responsibility:** Break down the user's question before any retrieval occurs.

**`_classify()`:** Iterates through `_PATTERNS` (ordered most-specific-first) and returns on first match. Structural questions ("create a dependency graph") match before analytical ("explain the root cause of each") which matches before explanatory ("why").

**`_extract_newline_topics()`:** Checks the *raw* query (before normalisation collapses `\n` to space) for a colon followed by newline-separated items. The browser's `<input>` strips newlines — the `<textarea>` in the frontend preserves them, making this path work when the user types multi-line.

**`_extract_capital_topics()`:** Fallback for when newlines are gone. Splits on the boundary between a lowercase character and a Capitalised word: "HTTP 429 errors **I**nvalid JSON" → ["HTTP 429 errors", "Invalid JSON"]. The regex `(?<=[a-z0-9])\s+(?=[A-Z][a-z])` specifically skips ALL-CAPS acronyms like HTTP, API, JSON that sit inside a phrase.

**`_expand()`:** Adds 1–2 synonyms per entity from a domain-agnostic synonym table. Result is used as the BM25 query string, improving recall for queries that use different vocabulary than the documents.

---

### `app/application/pipeline.py`

**Responsibility:** The orchestrator. Implements every gate and stage in sequence.

**The `answer()` method** (annotated):
```python
def answer(self, raw_query: str) -> Answer:
    # Step 0: Understand intent before doing anything
    analysis = self._understander.analyze(q.normalized, raw=raw_query)

    # Step 1: Cache check — cheapest possible path
    hit = self._cache.lookup(q_emb, scope)
    if hit: return self._from_cache(...)

    # Step 2: Ambiguity gate — nearly free
    if self._ambiguity(q.normalized): return Answer(clarification_needed=True, ...)

    # Steps 3-5: Build retriever ONCE, reuse across CRAG retry
    effective_top_n = rerank_top_n + analysis.extra_chunks
    effective_top_k = max(top_k, effective_top_n + 2)
    retrieved, support = self._retrieve_rerank(..., rerank_top_n=effective_top_n)

    # CRAG: rewrite and retry if support is poor
    while support < min_support_score and rewrites < max_rewrites:
        query_used = self._rewrite(query_used)
        retrieved, support = self._retrieve_rerank(...)

    # Groundedness gate — before paying for LLM
    grounded = self._groundedness(q.normalized, retrieved, sub_queries)
    if not retrieved or support < abstain_score or grounded < min_groundedness:
        return self._abstain(...)

    # LLM generation — most expensive step
    text = self._llm.generate(SYSTEM_PROMPT, build_prompt(..., answer_hint))

    # Post-generation gates
    if INSUFFICIENT_CONTEXT in text.upper(): return self._abstain(...)
    if confidence < min_confidence: return self._abstain(...)

    # Build and cache the answer
    cited = self._parse_citations(text, retrieved)
    self._cache.store(...)
    return Answer(text=text, confidence=confidence, citations=cited, ...)
```

**`_groundedness()` for multi-topic queries:** Scores groundedness against each sub-query independently and returns the best. Without this, a 6-topic question with a 30-word combined query would always score 3/30 = 0.10 on any single chunk — always failing the gate even when retrieval is excellent.

---

### `app/infrastructure/llm/grounded.py`

**Responsibility:** The single system prompt and prompt builder used by every LLM provider.

**Why centralised:** Anti-hallucination is a property of *what you ask*, not *which model answers*. Centralising the grounding constraints here means switching from Gemini to Groq can never accidentally remove the grounding guarantee.

**`build_prompt()` with `answer_hint`:**
```python
def build_prompt(question, passages, answer_hint=""):
    ctx = "\n\n".join(f"[{i+1}] {p}" for i, p in enumerate(passages))
    hint_line = f"\nResponse format: {answer_hint}" if answer_hint else ""
    return f"CONTEXT:\n{ctx}\n\nQUESTION: {question}{hint_line}\n\nGrounded answer:"
```

The numbered `[1]`, `[2]` format is essential for citation parsing later. The `answer_hint` line was added so the LLM knows to structure its response appropriately for the detected question type.

---

### `app/infrastructure/connectors/`

**Every connector implements the same 2-method protocol:**
- `can_handle(uri: str) → bool` — "is this my type of source?"
- `load(uri: str) → list[KnowledgeDocument]` — "fetch and normalise it"

**UrlConnector** is listed last in `connectors.enabled` because `can_handle` returns True for any `http://` or `https://` URL. Since `connectors.enabled` order determines priority, SharePoint and GitLab connectors (more specific) win first. The URL connector acts as a catch-all for generic web pages.

**`_extract_capital_topics()` in `query_understanding.py` parallels `UrlConnector`'s challenge:** both deal with content that arrives without explicit delimiters. This is a recurring theme in EKIP — handling user input that doesn't follow the expected format.

---

### `app/api/v1/routes.py`

**Responsibility:** HTTP boundary. Translates HTTP → domain calls → HTTP. Each handler is 3–8 lines.

**Why so thin:** Business logic in route handlers cannot be tested without spinning up a full HTTP server. Business logic in `pipeline.py`, `ingestion.py`, and `auth.py` can be tested with a plain Python object. The 4 pipeline tests in `test_pipeline.py` build a `Container` directly, never touching HTTP.

**Admin protection via `Depends(require_admin)`:** FastAPI's dependency injection means adding `dependencies=[Depends(require_admin)]` to any route injects the auth check as middleware for that route only. The check reads `Authorization: Bearer <token>` from the request header.

---

### `app/auth.py`

**Responsibility:** Simple in-memory admin token management. No external dependency.

**Token lifecycle:**
1. `POST /auth/login` with `{username, password}` → `verify_credentials()` → `create_token()` (64-char hex, 24h TTL) → token returned to client
2. Client stores token in `localStorage`, sends as `Authorization: Bearer <token>` header on admin requests
3. `require_admin()` dependency calls `is_valid(token)` — checks dict and expiry
4. `POST /auth/logout` → `revoke(token)` → removes from dict
5. Server restart → dict is empty → all sessions expired (tokens are not persisted)

**Limitation:** Single process only. A second uvicorn worker won't share the token dict. Production fix: store tokens in Redis with `SETEX key 86400 "1"`.

---

## Phase 6 — End-to-End Execution Flow

### Flow 1: Document Ingestion

User clicks "Upload a file" → selects `hr-policy.pdf` → browser sends `POST /api/v1/knowledge/upload` (multipart/form-data).

```
routes.upload_file(file: UploadFile)
  │
  ├─ file.read() → raw bytes
  ├─ dest = knowledge/sources/hr-policy.pdf
  ├─ dest.write_bytes(content)
  │
  └─ container.ingestion.ingest_uri(str(dest))
       │
       ├─ IngestionService._find_connector("...hr-policy.pdf")
       │    └─ PdfConnector.can_handle(".pdf") → True
       │
       ├─ PdfConnector.load("...hr-policy.pdf")
       │    ├─ from pypdf import PdfReader
       │    ├─ reader = PdfReader(uri)
       │    ├─ text = "\n\n".join(page.extract_text() for page in reader.pages)
       │    └─ make_doc(source="pdf", uri=uri, title="hr-policy", text=text)
       │         └─ KnowledgeDocument(id=sha1(uri), content_hash=sha256(text), ...)
       │
       ├─ IngestionService._process(doc)
       │    ├─ existing = store.get(doc.id)
       │    ├─ if existing.content_hash == doc.content_hash: return False (no-op)
       │    ├─ doc.version = existing.version + 1  (or 1 if new)
       │    ├─ doc.chunks = chunk_text(doc_id, text, chunk_size=800, overlap=120)
       │    │    └─ [Chunk(ordinal=0, text="..."), Chunk(ordinal=1, ...), ...]
       │    ├─ embeddings = embedder.embed([c.text for c in doc.chunks])
       │    │    └─ HashEmbedder._embed_one(text) for each chunk
       │    │         └─ [0.0, 0.3, -0.1, ...] × 256 (L2-normalised)
       │    ├─ chunk.embedding = emb for each chunk
       │    └─ store.upsert(doc)
       │         └─ write knowledge/docs/<id>/v1.json
       │
       └─ cache.invalidate_all()  ← corpus changed; old answers may be stale
            └─ DELETE FROM cache
```

**Result:** `{"ingested": [{"title": "hr-policy", "chunks": 12}]}`

---

### Flow 2: Query Answering

User types "How many sick days do I get?" → presses Enter → `POST /api/v1/chat {"query": "..."}`.

```
routes.chat(ChatRequest(query="How many sick days do I get?"))
  │
  └─ container.pipeline().answer("How many sick days do I get?")
       │
       │  ── Step 0: Understand ──────────────────────────────────────────────
       ├─ q = Query(raw="How many sick days do I get?",
       │             normalized="how many sick days do i get")
       ├─ analysis = QueryUnderstanding.analyze("how many sick days do i get", raw=q.raw)
       │    ├─ _classify() → matches "how many" → "factual"
       │    ├─ _extract_entities() → ["sick", "days"]
       │    ├─ _expand() → "sick" not in synonyms → query unchanged
       │    └─ QueryAnalysis(question_type="factual",
       │                      expanded_query="how many sick days do i get",
       │                      answer_hint="Give the specific number or fact directly. Cite [n].")
       │
       │  ── Step 1: Embed & Cache check ─────────────────────────────────────
       ├─ q_emb = HashEmbedder.embed(["how many sick days do i get"])[0]
       │    └─ [0.0, 0.1, -0.2, ...] × 256
       ├─ scope = _scope("how many sick days do i get")
       │    └─ sorted content words (min_len≥3, not stopwords): "days sick"
       ├─ hit = SQLiteSemanticCache.lookup(q_emb, "days sick")
       │    └─ SELECT ... WHERE scope='days sick' → rows found
       │    └─ for each row: cosine(q_emb, stored_emb) → 0.61 < 0.92 → MISS
       │
       │  ── Step 2: Ambiguity check ──────────────────────────────────────────
       ├─ _ambiguity("how many sick days do i get")
       │    └─ content words: ["sick", "days"] → 2 ≥ MIN_CONTENT_WORDS → PASS
       │
       │  ── Steps 3-5: Retrieve & Rerank ─────────────────────────────────────
       ├─ effective_top_n = 6 + 0 = 6, effective_top_k = max(15, 8) = 15
       ├─ retriever = HybridRetriever(BM25Retriever(store), VectorRetriever(store), 0.4, 0.6)
       ├─ _retrieve_rerank("how many sick days do i get", q_emb, timings, retriever)
       │    ├─ BM25Retriever.retrieve(top_k=30)
       │    │    ├─ q_tokens = ["sick", "days"] (and others after stopword removal)
       │    │    ├─ bm25.get_scores(q_tokens) → [0.8, 0.3, 0.0, ...] per chunk
       │    │    └─ top 30, filter zero-overlap, normalise → [RetrievedChunk(score=1.0), ...]
       │    ├─ VectorRetriever.retrieve(top_k=30)
       │    │    ├─ sims = self._matrix @ q_emb (NumPy dot product)
       │    │    └─ top 30 by cosine similarity → [RetrievedChunk(score=0.4), ...]
       │    ├─ HybridRetriever fusion: score = 0.4×bm25 + 0.6×vector
       │    └─ LexicalReranker.rerank(query, candidates, top_n=6)
       │         ├─ q_terms = {"sick", "days"}
       │         ├─ for each chunk: coverage = |{sick,days} ∩ chunk_terms| / 2
       │         └─ blended = 0.5×retrieval_score + 0.5×coverage → top 6
       │
       │  ── CRAG check ────────────────────────────────────────────────────────
       ├─ support = ranked[0].score = 0.78 > min_support_score(0.35) → PASS
       │
       │  ── Groundedness check ────────────────────────────────────────────────
       ├─ _groundedness("how many sick days do i get", retrieved, sub_queries=None)
       │    ├─ q_terms = {"sick", "days"} (after _STOP_PIPELINE filter)
       │    ├─ top chunk text contains both "sick" and "days" → coverage = 2/2 = 1.0
       │    └─ 1.0 > min_groundedness(0.30) → PASS
       │
       │  ── LLM Generation ────────────────────────────────────────────────────
       ├─ passages = [chunk.text for chunk in retrieved]  # top 6 chunks
       ├─ prompt = build_prompt("How many sick days do I get?", passages,
       │                         answer_hint="Give the specific number or fact directly. Cite [n].")
       │    └─ "CONTEXT:\n[1] Sick leave policy...\n[2] ...\n\nQUESTION: ...
       │         \nResponse format: Give the specific number...\n\nGrounded answer:"
       ├─ text = GeminiLLM.generate(SYSTEM_PROMPT, prompt, temperature=0.0)
       │    ├─ urllib.request.Request(gemini_url, body, headers)
       │    ├─ urlopen(req, timeout=60)
       │    └─ response["candidates"][0]["content"]["parts"][0]["text"]
       │         → "Full-time employees receive 10 sick days per calendar year [1]."
       │
       │  ── Post-generation gates ─────────────────────────────────────────────
       ├─ "INSUFFICIENT_CONTEXT" in text.upper() → False → PASS
       ├─ confidence = min(max(0.78, 0.0), 1.0) = 0.780
       ├─ 0.780 > min_confidence(0.35) → PASS
       │
       │  ── Citations & Cache store ───────────────────────────────────────────
       ├─ _parse_citations(text, retrieved)
       │    ├─ CITATION_PATTERN.findall(text) → {1}
       │    └─ [Citation(doc_title="hr-policy", chunk_id="abc123")]
       ├─ cache.store(question, q_emb, scope="days sick", answer=text, payload={...})
       │    └─ INSERT INTO cache (question, scope, embedding, answer, ...) VALUES (...)
       │
       └─ return Answer(
              text="Full-time employees receive 10 sick days per calendar year [1].",
              confidence=0.780,
              citations=[Citation(...)],
              retrieved=[RetrievedChunk(...), ...],
              question_type="factual",
              timings_ms={"cache_ms": 0.31, "retrieval_ms": 1.2, "llm_ms": 1987, "total_ms": 1989}
          )
```

**API serialisation** (`answer_to_dict`):
- Strips chunk embeddings (256 floats × N chunks = too large, internal detail)
- Trims source snippets to 280 chars
- Returns clean JSON envelope `{"ok": true, "data": {...}}`

---

## Phase 7 — Production Review

### Strengths

**1. Structural anti-hallucination**
Three independent gates block low-confidence or off-topic answers before they reach the user. The `StubLLM` is *extractive by construction* — it literally cannot hallucinate because it can only return text that already exists in retrieved passages. With Gemini/Groq, the grounding constraints in the system prompt + the `INSUFFICIENT_CONTEXT` sentinel + the confidence gate provide defence in depth.

**2. Clean port-adapter separation**
Every swap point (LLM, embeddings, store, cache, retriever, reranker, connector) is behind a Protocol. Swapping SQLite→Redis requires implementing one class and updating one line in `container.py`. None of the business logic changes. This is how you build systems that survive infrastructure decisions changing under you.

**3. Config-driven, no code changes for deployment**
`providers: ["gemini", "groq", "stub"]` in config.yaml changes which LLM is used without touching code. The cascade means the system degrades gracefully rather than hard-failing. `GET /api/v1/config` always surfaces `llm_active` so a silent fallback is never invisible.

**4. Idempotent ingestion**
Re-ingesting an unchanged file is a true no-op (content hash comparison). Re-ingesting a changed file increments the version but preserves history (`v1.json`, `v2.json`, ...). The semantic cache is invalidated only when the corpus genuinely changes.

**5. Adaptive retrieval for complex queries**
Multi-topic compound questions trigger per-topic retrieval with per-topic reranking, producing fair coverage scores for each topic. The effective `top_k` and `top_n` scale automatically with the number of detected topics, so a 6-topic question gets the chunks it needs without manual tuning.

---

### Weaknesses

**1. HashEmbedder is not semantically meaningful**
This is the single biggest quality gap. HashEmbedder is a bag-of-words with noise. "Annual leave" and "vacation days" get completely different embeddings. The vector retrieval component provides almost no benefit over BM25 alone until this is replaced.

**Fix:** `pip install sentence-transformers`, implement `SentenceTransformerEmbedder(IEmbeddingProvider)`, set `embeddings.provider: sentence_transformers` in config. `Container._build_embedder` already raises `NotImplementedError` for this — the slot is prepared.

**2. FileKnowledgeStore loads everything into RAM**
At startup, every stored document (with all chunks and embeddings) is loaded into a Python dict. For a small knowledge base (<100 documents, <10,000 chunks) this is fine. At enterprise scale (10,000 documents, 1M+ chunks) this fails: multi-GB RAM usage, slow startup, and the vector retrieval matrix becomes too large for efficient NumPy operations.

**Fix:** Migrate to PostgreSQL + pgvector (IKnowledgeStore port is ready). This also enables multi-instance deployment.

**3. In-memory auth tokens**
A server restart clears all admin sessions. Multi-instance deployments (two uvicorn workers) don't share token state. Not a correctness problem for single-instance, but a production gap.

**Fix:** Redis with `SETEX token_hex 86400 username`.

**4. No quantitative evaluation harness**
The 4 contract tests verify routing behaviour (grounded/cached/clarify/abstain) but not answer *quality*. There is no golden Q&A dataset, no faithfulness scoring, no relevance metrics. This means regressions in answer quality are invisible.

**Fix:** Build a small golden dataset (50–100 question/answer pairs). Score using a faithfulness metric (RAGAS, or an LLM-as-judge setup). Run in CI on every pull request.

**5. Retriever rebuilt every query**
`Container.retriever_factory()` builds a fresh `BM25Retriever` and `VectorRetriever` every single request. BM25Okapi tokenises the entire corpus; VectorRetriever builds a NumPy matrix. For a small corpus this takes ~1ms. For 10,000 chunks it could take 100ms+ per request.

**Fix:** Cache the built retriever in the Container; invalidate it when `IngestionService` detects a corpus change (already tracked by `_process()` returning `True`).

---

### Missing Production Features

| Feature | Current State | Fix |
|---|---|---|
| Real embeddings | HashEmbedder (bag-of-words) | sentence-transformers or API embedding |
| Vector database | NumPy in-memory matrix | pgvector, Qdrant, or Pinecone |
| Streaming LLM responses | Full response before render | SSE / Server-Sent Events |
| Multi-tenancy | Single knowledge base | Namespace documents by tenant |
| Document version approval workflow | Model defined, no endpoint | KnowledgeUpdateProposal endpoints |
| Audit logging | Basic file log | Structured per-request log with query_id |
| Rate limiting | None | API gateway or FastAPI middleware |
| Horizontal scaling | Single process | Stateless app + Redis cache + Postgres store |
| Metrics / observability | None | Prometheus + Grafana; latency by stage |
| PDF OCR | Fails on scanned PDFs | AWS Textract / Tesseract integration |
| Cross-encoder reranking | Lexical coverage reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` |

---

### Security Considerations

**Secrets management:** API keys (Gemini, Groq, admin password) live only in environment variables, never in YAML. The `.gitignore` excludes `.env`. The `GROQ_API_KEY` format validator (`startswith("gsk_")`, length check) catches copy-paste errors before they reach the API.

**CORS:** Currently `allow_origins=["*"]`. Acceptable for internal tools. For internet-facing deployments, restrict to your frontend's domain.

**Admin auth:** Username/password via HTTPS, 64-char tokens with 24h TTL. Not suitable for multi-user systems (single shared admin credential). For multi-user, implement OAuth2 + RBAC.

**Input validation:** Pydantic validates all request bodies. Query length is capped at 2000 characters. File uploads are saved before ingestion; if ingestion fails, the file is cleaned up.

**Prompt injection:** The system prompt is sent as `systemInstruction` (Gemini) or the `system` role message (Groq/Qwen), not concatenated into the user prompt. This provides structural separation between the grounding instructions and user input — harder to override than simple string concatenation.

---

### Performance Bottlenecks (in order of impact)

1. **LLM call (~2000ms):** Dominates everything. The semantic cache is the primary mitigation — once warmed, common questions return in <1ms. Streaming (`generate_content_stream`) reduces *perceived* latency without reducing actual generation time.

2. **Retriever construction (~1–50ms depending on corpus size):** Rebuilt every request. Cache it between requests; invalidate on corpus changes.

3. **Semantic cache lookup (linear scan, O(N) per scope):** For small N (hundreds of cached questions) this is negligible. At thousands of entries, build an index on `scope` or move to Redis with vector search.

4. **Embedding generation (milliseconds with HashEmbedder, 50–200ms with a real model):** Batching mitigates this. Ingestion already batches all chunks in one `embed()` call. Query embedding is a single call.

---

### Suggested Improvements: Roadmap

**Immediate (highest ROI, no architecture change):**
1. Replace `HashEmbedder` with `sentence-transformers` — single file, existing config slot
2. Replace `LexicalReranker` with a cross-encoder — single file, existing config slot
3. Cache the retriever between requests

**Short-term (small architecture changes):**
4. Add SSE streaming to the `/chat` endpoint
5. Add a golden Q&A evaluation set and RAGAS scoring to CI
6. Implement Redis for semantic cache and admin tokens

**Medium-term (infrastructure changes):**
7. Migrate `FileKnowledgeStore` to PostgreSQL + pgvector
8. Add per-request structured logging with `query_id` as trace key
9. Implement the `KnowledgeUpdateProposal` approval workflow

**Long-term (architectural evolution):**
10. Multi-tenancy (namespace isolation per organisation)
11. Agentic multi-hop retrieval (for questions requiring synthesis across multiple reasoning steps)
12. Reranking with LLM-as-judge for highest-stakes queries

---

## Summary

EKIP is a production-minded RAG system that makes the right tradeoffs for a local-first, single-team deployment:

- **Correctness over completeness** — it abstains rather than hallucinating
- **Simplicity over feature-richness** — no LangChain, no agent framework, ~2000 lines of readable Python
- **Explicit over implicit** — every threshold is a named config value, every fallback is logged and surfaced via the `/config` endpoint
- **Ports everywhere** — the architecture anticipates the infrastructure it doesn't yet need (Postgres, Redis, cross-encoder, real embeddings) by defining clean interfaces for every swap point

The gap between "impressive local demo" and "enterprise production system" is primarily: real embeddings, a vector database, streaming responses, and an evaluation harness. All four are architectural slots that already exist — they just need filling.
