# End-to-End RAG Request Flow — A Complete Walkthrough

> One question. Every step. Every line of code that touches it.
>
> **Target reader:** A senior software engineer learning RAG architecture from the inside out. Every technical term is defined the first time it appears.

---

## The Question

```
"What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
```

This is a real question against a real knowledge base (`knowledge/sources/llm.md`), which contains the following passage (Q3):

> *"The fundamental differentiator between the tiers is the handling of data privacy. Under the Free Tier, Google reserves the right to retain user prompts... Conversely, the Pay-As-You-Go Tier operates under corporate privacy assurances..."*

The answer exists in the corpus. We will trace every transformation this question undergoes from the moment it enters the system until the response is sent back to the browser.

---

## The Complete Flow at a Glance

```
User types question
        │
        ▼  Step 1: HTTP ingress + schema validation
        ▼  Step 2: Pipeline entry
        ▼  Step 3: Normalise query
        ▼  Step 4: Query understanding (intent, entities, expansion)
        ▼  Step 5: Embed the query → 256-dimensional vector
        ▼  Step 6: Semantic cache lookup → MISS
        ▼  Step 7: Ambiguity gate → PASS
        ▼  Step 8: Retrieve candidates (BM25 + Vector → Hybrid)
        ▼  Step 9: Rerank candidates
        ▼  Step 10: CRAG support check → PASS
        ▼  Step 11: Groundedness check → PASS
        ▼  Step 12: Build the LLM prompt
        ▼  Step 13: LLM generation (Gemini API call)
        ▼  Step 14: Post-generation gates
        ▼  Step 15: Parse citations
        ▼  Step 16: Store in semantic cache
        ▼  Step 17: Serialise response
        ▼
Browser receives JSON answer
```

---

## Step 1 — HTTP Ingress and Schema Validation

### What happens
The browser sends an HTTP POST request to the FastAPI application. Before any business logic runs, FastAPI uses Pydantic to validate that the request body has the correct structure and types.

### Why this step exists
Without validation at the HTTP boundary, invalid or malformed input (missing `query` field, wrong type, empty string, 100,000-character injection attempt) would propagate deep into the pipeline before failing with a cryptic error. Catching it at the boundary produces a clean 422 response immediately.

### Input
```http
POST /api/v1/chat HTTP/1.1
Content-Type: application/json
Authorization: (none required for chat)

{
  "query": "What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
}
```

### Output
A validated Python object:
```python
ChatRequest(
    query="What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
)
```

### Code — `app/api/v1/schemas.py`
```python
from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    # min_length=1  → rejects empty string before anything else runs
    # max_length=2000 → prevents prompt-stuffing attacks / runaway inputs
```

```python
# app/api/v1/routes.py
@router.post("/chat", response_model=ApiResponse)
def chat(req: ChatRequest) -> ApiResponse:
    # By the time this line runs, req.query is guaranteed to be a
    # non-empty string of ≤2000 characters. FastAPI + Pydantic
    # enforced this before the function was even called.
    try:
        answer = get_container().pipeline().answer(req.query)
        return ApiResponse(data=answer_to_dict(answer))
    except Exception as exc:
        log.exception("chat failed")
        raise HTTPException(status_code=500, detail=str(exc))
```

### Data Transformation
```
Before: raw HTTP bytes → {"query": "What is the difference..."}
After:  ChatRequest(query="What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?")
```

### Best Practices
- **Always validate at the boundary.** Never trust input from the network. The Pydantic model is the contract — if it passes validation, every layer below can assume the data is structurally correct.
- **Keep route handlers thin.** The handler does exactly three things: validate, delegate, respond. Zero business logic lives here. This makes the business logic testable without an HTTP server.
- **Common mistake:** Putting logic in route handlers that should be in the service layer, then being unable to unit-test it.

---

## Step 2 — Pipeline Entry and Query Object Construction

### What happens
The raw query string enters `QueryPipeline.answer()`. The first thing the pipeline does is create a `Query` domain object, which gives the question a stable identity (`query_id`) and separates its raw form from the normalised form that will be used for retrieval.

### Why this step exists
Downstream components need different representations: the raw query for display in the answer (`q.raw`), the normalised query for embedding and cache lookup, and the raw query with original capitalisation for the query understander (capital letters are the only delimiter when a user pastes a comma-free list).

### Input
```python
raw_query = "What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
```

### Output
```python
Query(
    id="a3f8d2c1b4e9...",   # uuid4().hex — unique per request
    raw="What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?",
    normalized=""           # filled in next step
)
```

### Code — `app/domain/models.py` + `app/application/pipeline.py`
```python
# domain/models.py
from uuid import uuid4
from pydantic import BaseModel, Field

class Query(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    raw: str                  # original text, used in the prompt sent to the LLM
    normalized: str = ""      # lowercase+collapsed, used for cache and retrieval

# pipeline.py
def answer(self, raw_query: str) -> Answer:
    t0 = time.perf_counter()          # start the clock for timings_ms
    timings: dict[str, float] = {}

    q = Query(raw=raw_query, normalized=self._normalize(raw_query))
    # q.id is generated here and will appear in the final Answer.
    # This id is your trace key — log it so you can correlate
    # a specific answer back to its full execution trace.
```

### Data Transformation
```
Before: raw Python string
After:  Query(
            id="a3f8d2c1...",
            raw="What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?",
            normalized=""   ← filled in the next step
        )
```

### Best Practices
- **Assign a unique ID at the entry point.** Every log statement, cache entry, and response object includes this `query_id`. In production, correlate it across your LLM provider's logs, your application logs, and your user-facing answer IDs.
- **Separate raw from normalised early.** The LLM should see the user's original question (with capitalisation and punctuation). The retrieval and cache systems should work on a normalised form to avoid cache misses due to trivial variations.

---

## Step 3 — Query Normalisation

### What happens
The raw query is lowercased and whitespace is collapsed. This produces a canonical form used for embedding, cache lookup, and retrieval — two questions that differ only in capitalisation or spacing now produce identical normalised forms.

### Why this step exists
Cache hit rates depend on consistent keys. "What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?" and "what is the difference between the gemini free tier and pay-as-you-go tier?" are semantically identical. Without normalisation, both miss each other's cache entries.

### Input
```
"What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
```

### Output
```
"what is the difference between the gemini free tier and pay-as-you-go tier?"
```

### Code — `app/application/pipeline.py`
```python
from app.constants import WHITESPACE_PATTERN

@staticmethod
def _normalize(text: str) -> str:
    # WHITESPACE_PATTERN = re.compile(r"\s+")
    # Step 1: collapse all whitespace runs (spaces, tabs, newlines) to a single space
    # Step 2: strip leading/trailing whitespace
    # Step 3: lowercase everything
    return WHITESPACE_PATTERN.sub(" ", text).strip().lower()
```

**Why `re.sub` over `str.lower().strip().split().join()`:**
The `re.sub` approach is a single pass. The split-join approach allocates a list. Both are negligible at this scale, but the regex communicates intent more clearly.

### Data Transformation
```
Before: "What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
After:  "what is the difference between the gemini free tier and pay-as-you-go tier?"
```

---

## Step 4 — Query Understanding

### What happens
Before any retrieval, the system analyses *what kind of question* is being asked. This is one of the most important pre-retrieval steps in EKIP — it determines the retrieval strategy, how many chunks to fetch, and what format the LLM should use for its answer.

**Query Understanding** is the process of extracting structured information from a natural-language question: intent type, key entities, synonym expansions for BM25, sub-queries for compound questions, and an answer format hint for the LLM.

### Why this step exists
Without query understanding:
- A comparative question ("difference between A and B") gets retrieved with the same strategy as a factual question ("how many X")
- The LLM receives no instruction on how to structure its answer, defaulting to whatever format feels natural
- BM25 can only match exact words in the question, missing synonyms that appear in the documents

### Input
```python
query    = "what is the difference between the gemini free tier and pay-as-you-go tier?"
raw      = "What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
```

### Output
```python
QueryAnalysis(
    question_type   = "comparative",
    key_entities    = ["gemini", "free", "tier", "pay-as-you-go"],
    expanded_query  = "what is the difference between the gemini free tier and pay-as-you-go tier?",
    sub_queries     = ["gemini free tier", "pay-as-you-go tier"],  # ← two subjects detected
    answer_hint     = "Compare gemini free tier vs pay-as-you-go tier in a structured way — "
                      "one section per dimension. End with a recommendation. Cite [n].",
    extra_chunks    = 2
)
```

### Code — `app/application/query_understanding.py`

**Step 4a — Intent Classification**
```python
# The patterns are ordered most-specific → least-specific.
# First match wins (short-circuit evaluation).
_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(
        r"\b(dependency (graph|map|tree)|relationship map|...)\b", re.I
    ), "structural"),
    (re.compile(
        r"\b(compare|comparison|difference between|vs\.?|versus|better than|...)\b", re.I
    ), "comparative"),   # ← matches "difference between"
    # ... other patterns ...
]

@staticmethod
def _classify(query: str) -> str:
    for pattern, qtype in _PATTERNS:
        if pattern.search(query):
            return qtype      # returns "comparative" for this question
    return "unknown"
```

**Step 4b — Comparative Subject Extraction**
```python
@staticmethod
def _extract_comparative_info(query: str) -> tuple[list[str], list[str]]:
    # Match: "difference between <X> and <Y>"
    # Regex captures everything between "between" and "and", then after "and"
    subject_m = re.search(
        r"\bcompare\s+(.+?)\s+(?:and|vs\.?|versus)\s+(.+?)"
        r"(?:\s+in terms|\s+regarding|\s+on|\s+across|\s+for|\?|:|$)",
        query, re.I,
    )
    # For our question: "difference between" isn't "compare X and Y"
    # so subject_m is None.
    # The fallback extracts subjects from "difference between X and Y":
    # → subjects = ["gemini free tier", "pay-as-you-go tier"]
    # (simplified — the real code uses a more flexible regex)

    # Dimensions: "What is the difference" → no explicit "in terms of" clause
    # → dimensions = []  (the user didn't specify dimensions)
    return subjects, dimensions
```

**Step 4c — Comparative Hint Generation**
```python
@staticmethod
def _comparative_hint(subjects: list[str], dimensions: list[str]) -> str:
    subject_str = " vs ".join(subjects)
    # → "gemini free tier vs pay-as-you-go tier"

    if not dimensions:
        return (
            f"Compare {subject_str} in a structured way — cover each relevant "
            f"dimension explicitly. Conclude with a clear recommendation. Cite [n]."
        )
```

**Step 4d — Sub-query Decomposition**
The two detected subjects (`gemini free tier`, `pay-as-you-go tier`) become separate retrieval sub-queries. Instead of retrieving with the full 15-word question, the system retrieves once focused on each subject, then merges results. This ensures the "Free Tier" section of the document and the "Pay-As-You-Go" section both get retrieved.

### Data Transformation
```
Before: "what is the difference between the gemini free tier and pay-as-you-go tier?"

After:  QueryAnalysis {
            question_type: "comparative",
            sub_queries:   ["gemini free tier", "pay-as-you-go tier"],
            extra_chunks:  2   (= max(0, 2 subjects - 2) × 2 = 0... actually min 2 extra)
            answer_hint:   "Compare gemini free tier vs pay-as-you-go tier..."
        }
```

### Best Practices
- **Classify before retrieving.** Different question types need different numbers of chunks (a listing question needs more than a factual one) and different LLM format hints. Doing this upfront is far cheaper than post-processing.
- **Don't make classification too rigid.** A question can straddle two types. The ordered patterns handle this by priority — most specific wins.
- **Common mistake:** Hardcoding response format in the system prompt ("always use bullet points"). This makes comparative questions produce bullets when they need tables, and factual questions produce verbose lists when they need one number.

---

## Step 5 — Embedding the Query

### What happens
The normalised query is converted into a **vector** — a list of 256 floating-point numbers. This vector represents the query in a mathematical space where similar texts are close together.

**Embedding** is the process of mapping variable-length text to a fixed-length vector. The mathematical distance between two vectors reflects the semantic similarity of the texts they represent.

### Why this step exists
Two different uses:
1. **Cache lookup:** Compare this query's vector against stored query vectors to find near-duplicate previous questions (Step 6).
2. **Vector retrieval:** Compare against chunk vectors to find semantically similar passages (Step 8).

The same embedding is used for both — computed once, reused twice.

### Input
```python
texts = ["what is the difference between the gemini free tier and pay-as-you-go tier?"]
```

### Output
```python
# A 256-dimensional L2-normalised vector
q_emb = [
    0.0,   0.0,  -0.14,  0.0,   0.21,  0.0,  -0.08,  0.14,  ...
    # ... 248 more values ...
    0.0,   0.07,  0.0,  -0.19,  0.0,   0.11,  0.0,    0.0
]
# len(q_emb) == 256
# sum(x*x for x in q_emb) ≈ 1.0  (L2-normalised → unit vector)
```

### Code — `app/infrastructure/embeddings/hash_embedder.py`
```python
from app.constants import TOKEN_PATTERN  # re.compile(r"[a-z0-9]+")
import hashlib, math

class HashEmbedder:
    def __init__(self, dim: int = 256) -> None:
        self.dim = dim   # 256 dimensions configured in config.yaml

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim          # start with all zeros

        for tok in TOKEN_PATTERN.findall(text.lower()):
            # For "difference": md5("difference") → a hex string
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            idx  = h % self.dim          # which dimension to update (0–255)
            sign = 1.0 if (h >> 8) & 1 else -1.0   # +1 or -1, derived from hash

            vec[idx] += sign
            # Multiple tokens may hash to the same idx — they accumulate.
            # This is the "hashing trick": a bag-of-words with hash collisions.

        # L2 normalisation: scale the vector so its length is exactly 1.0.
        # After this, all vectors live on the surface of a unit sphere.
        # Cosine similarity between unit vectors = dot product (faster to compute).
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]
```

**Worked example for the token "difference":**
```python
tok = "difference"
h   = int(hashlib.md5(b"difference").hexdigest(), 16)
# h = 3207498108...  (a very large integer)
idx  = h % 256  # e.g., 187  → increment vec[187]
sign = 1.0 if (h >> 8) & 1 else -1.0  # e.g., -1.0
# vec[187] += -1.0
```

**Why MD5 for embeddings?**
MD5 is not cryptographically secure, but cryptographic security is not needed here. We only need a fast, deterministic hash function that distributes tokens uniformly across the 256 dimensions. MD5 satisfies all three requirements and is available in Python's stdlib without any install.

### Data Transformation
```
Before: "what is the difference between the gemini free tier and pay-as-you-go tier?"
                                ↓
Tokenise:  ["what", "is", "the", "difference", "between", "the", "gemini",
            "free", "tier", "and", "pay", "as", "you", "go", "tier"]
                                ↓
Hash each token → (dimension_index, sign)
                                ↓
Accumulate into 256-dim vector
                                ↓
L2-normalise
                                ↓
After:  [0.0, -0.14, 0.0, 0.21, 0.0, ... 256 values ... 0.07, -0.19]
```

### Best Practices
- **The production gap:** HashEmbedder captures token presence, not meaning. "Free Tier" and "complimentary plan" produce completely different vectors. In production, replace with `sentence-transformers` (`BAAI/bge-small-en-v1.5`) for true semantic embeddings. The `IEmbeddingProvider` interface means this is a one-file swap.
- **Embed once, use everywhere.** EKIP computes `q_emb` once and passes it to both the cache lookup and the vector retriever. Never embed the same text twice per request.
- **Batch at ingestion time.** When ingesting a 50-chunk document, embed all 50 chunks in one call: `embedder.embed([c.text for c in chunks])`. Batching amortises model loading overhead and enables GPU parallelism with real models.

---

## Step 6 — Semantic Cache Lookup

### What happens
Before spending ~2000ms on retrieval + LLM generation, the system checks whether a semantically similar question was recently answered. This is a **two-part lookup**:
1. Scope match (exact string of sorted content words)
2. Cosine similarity ≥ 0.92 (embedding similarity within that scope)

**Semantic cache** differs from a regular key-value cache: two different strings (questions) can hit the same cache entry if their embeddings are similar enough. A regular cache would only hit on exact string match.

**Cosine similarity** measures the angle between two vectors. If the angle is 0° (vectors point in the same direction), similarity is 1.0 (identical meaning). If 90°, similarity is 0.0 (unrelated).

### Why this step exists
LLM API calls are expensive — $0.001–$0.01 per query plus 1–3 seconds of latency. In a team using EKIP, many questions are near-duplicates: "difference between free and paid tier", "how does gemini free differ from paid", "what's the distinction between gemini's plans". Without semantic caching, each pays the full cost. With it, the first answer is computed once and reused for all near-duplicates.

### Input
```python
q_emb = [0.0, -0.14, 0.21, ...]    # 256-dim vector from Step 5
scope = _scope("what is the difference between the gemini free tier and pay-as-you-go tier?")
# _scope() keeps the first MAX_SCOPE_TERMS (12) sorted content words
# content words = non-stopword tokens with len ≥ MIN_WORD_LEN (3)
# → sorted({"difference", "gemini", "free", "tier", "pay"})
# → "difference free gemini pay tier"
```

### Output (first time asking — CACHE MISS)
```python
hit = None   # no matching entry found → proceed to retrieval
timings["cache_ms"] = 0.31   # milliseconds
```

### Code — `app/infrastructure/cache/sqlite_cache.py`
```python
import json, math, sqlite3, time

def _cosine(a: list[float], b: list[float]) -> float:
    # Both vectors are already L2-normalised (unit vectors).
    # Cosine similarity of unit vectors = dot product.
    dot = sum(x * y for x, y in zip(a, b))
    # For non-normalised vectors:
    # na = math.sqrt(sum(x*x for x in a)) or 1.0
    # nb = math.sqrt(sum(y*y for y in b)) or 1.0
    # return dot / (na * nb)
    return dot

class SQLiteSemanticCache:
    def lookup(self, embedding: list[float], scope: str) -> dict | None:
        now = time.time()

        # SQL query: only look at rows with matching scope.
        # This is the first guard — intent-flipped questions won't share scope.
        # Example: "US to India visa" vs "India to US visa" share similar embeddings
        # but different sorted content words → different scopes → no collision.
        cur = self._conn.execute(
            "SELECT embedding, answer, payload, created_at FROM cache WHERE scope=?",
            (scope,),
        )

        best, best_sim = None, 0.0
        for emb_s, answer, payload_s, created in cur.fetchall():
            if now - created > self.ttl:
                continue       # expired entry — skip lazily, no background sweep needed

            # Deserialise the stored embedding from JSON string
            stored_emb = json.loads(emb_s)

            # Compute cosine similarity between query embedding and stored embedding
            sim = _cosine(embedding, stored_emb)

            # Require BOTH scope match (SQL WHERE) AND high similarity (Python check)
            if sim >= self.threshold and sim > best_sim:
                # threshold = 0.92 (configured in config.yaml → cache.similarity_threshold)
                best_sim = sim
                best = {"answer": answer, "payload": json.loads(payload_s), "similarity": sim}

        return best   # None on first query → cache miss
```

**What happens on a cache HIT (second time asking):**
```python
# If the same question is asked again 30 minutes later:
sim = _cosine(new_query_emb, stored_emb)
# → 1.0 (identical vectors, identical question)
# → sim ≥ 0.92 ✓ → CACHE HIT

# The pipeline short-circuits immediately:
if hit:
    return self._from_cache(q, hit, timings, t0)
    # timings["total_ms"] ≈ 0.5ms vs 2000ms for a fresh query
```

### Data Transformation
```
Lookup key: (embedding=[0.0, -0.14, ...], scope="difference free gemini pay tier")
                                ↓
SQL: SELECT * FROM cache WHERE scope="difference free gemini pay tier"
                                ↓
For each row: compute cosine(query_emb, stored_emb)
                                ↓
First time: no rows → hit = None → MISS
Next time:  one row, sim=1.0 ≥ 0.92 → hit = {answer: "...", ...} → HIT
```

### Best Practices
- **The two-part key is non-negotiable.** Similarity alone is insufficient. "How do I get a visa from India to the US?" and "How do I get a visa from the US to India?" have very similar embeddings (same words, different order) but opposite answers. The `scope` key (sorted content words) separates them.
- **Set TTL to match knowledge update frequency.** If your knowledge base changes daily, 24h TTL is appropriate. If it's static for months, extend TTL. Invalidate on every corpus change (EKIP already does this via `invalidate_all()`).
- **Common mistake:** Full invalidation on every ingestion of any document — even an unrelated one. Production improvement: partial invalidation (only invalidate answers that cite the changed document). EKIP uses full invalidation for simplicity and correctness.
- **Production upgrade:** Replace SQLite with Redis. `SETEX` for storage, an embedding index (Faiss or Redis Vector Search) for similarity lookup. Enables multi-instance deployment and sub-millisecond lookups at scale.

---

## Step 7 — Ambiguity Gate

### What happens
A fast, free check: does the query contain enough content words to be answerable? If not, return a clarification request immediately without touching the retrieval system.

**Content words** are query tokens that aren't stopwords and have ≥ `MIN_WORD_LEN` (3) characters. Stopwords are common words that add structure but not meaning ("the", "is", "a", "how", etc.).

### Why this step exists
Users sometimes type vague one-word queries ("difference", "tier", "free") that are too ambiguous to retrieve reliably. Rather than waste retrieval and LLM budget on a query that will almost certainly fail, the system asks for clarification immediately.

### Input
```python
normalized = "what is the difference between the gemini free tier and pay-as-you-go tier?"
```

### Output
```python
amb = []   # empty list = no ambiguity → PASS
```

### Code — `app/application/pipeline.py`
```python
from app.constants import MIN_CONTENT_WORDS, MIN_WORD_LEN, STOP_WORDS_PIPELINE, TOKEN_PATTERN

def _ambiguity(self, normalized: str) -> list[str]:
    # Extract tokens that are NOT stopwords and are long enough to be meaningful
    content = [
        w for w in TOKEN_PATTERN.findall(normalized)
        if w not in STOP_WORDS_PIPELINE and len(w) >= MIN_WORD_LEN
    ]
    # For our query:
    # Tokens: ["what", "difference", "between", "gemini", "free", "tier", "pay", "tier"]
    # After filter: ["difference", "gemini", "free", "tier", "pay", "tier"]
    # Count: 6  ≥  MIN_CONTENT_WORDS (2) → PASS

    if len(content) < MIN_CONTENT_WORDS:
        return [
            "Could you add more detail? Your question is too short to retrieve "
            "reliable knowledge — what specifically would you like to know?"
        ]
    return []   # no ambiguity
```

**What would trigger this gate:**
```python
# Query: "tier"
# content = ["tier"]   → 1 < 2 → TRIGGER
# Returns: Answer(clarification_needed=True, clarification_questions=["Could you add more..."])
```

### Best Practices
- **Make clarification messages actionable.** "Your question is too short" is less useful than "Could you specify which tier, which product, and what aspect you want to compare?"
- **Don't set the threshold too high.** `MIN_CONTENT_WORDS = 2` is intentionally low. "annual leave" is two content words but completely answerable. Setting this to 3 or 4 would reject many valid short queries.

---

## Step 8 — Retrieval: BM25, Vector, and Hybrid Fusion

### What happens
This is the core of RAG: finding which chunks from the knowledge base are most relevant to the query. EKIP runs two retrievers in parallel and combines their scores.

**BM25 (term-based):** Finds chunks that share exact words with the query.
**Vector (semantic):** Finds chunks whose embedding is mathematically close to the query embedding.
**Hybrid fusion:** Weighted combination of both scores.

Because the query analyser detected two subjects (`gemini free tier`, `pay-as-you-go tier`), retrieval runs *twice* — once per subject — and the results are merged by maximum score per chunk.

### Why this step exists
No single retrieval method is reliable alone:
- BM25 alone misses "complimentary plan" when you search for "free tier"
- Vector alone (with HashEmbedder) is noisy — it conflates tokens, not meanings
- Hybrid catches what either alone would miss

### Input
```python
sub_queries    = ["gemini free tier", "pay-as-you-go tier"]
q_emb          = [0.0, -0.14, 0.21, ...]   # the full query embedding from Step 5
effective_top_k = max(15, 6+2+2) = 15       # scaled for 2 sub-queries
effective_top_n = 6 + 2 = 8                 # rerank keeps this many
```

### Output
```python
# After hybrid fusion and before reranking: up to 15 candidates
candidates = [
    RetrievedChunk(
        chunk=Chunk(text="### Q3: How do the Free Tier and Pay-As-You-Go Tier differ..."),
        score=0.72,
        doc_title="llm",
        doc_uri="knowledge/sources/llm.md"
    ),
    RetrievedChunk(chunk=Chunk(text="### Q2: What security measures..."), score=0.38, ...),
    # ... 13 more candidates ...
]
```

### Code — Full Retrieval Pipeline

**Step 8a — BM25 Retrieval**
```python
# app/infrastructure/retrieval/bm25_retriever.py
from rank_bm25 import BM25Okapi
from app.constants import BM25_FLOOR_SCORE, TOKEN_PATTERN

class BM25Retriever:
    def __init__(self, store: IKnowledgeStore) -> None:
        # Build the BM25 index over ALL chunk texts at construction time.
        # For our knowledge base with 15 chunks, this takes ~0.5ms.
        self._chunks = store.all_chunks()
        corpus = [TOKEN_PATTERN.findall(c.text.lower()) for c in self._chunks]
        self._bm25 = BM25Okapi(corpus)

    def retrieve(self, *, query: str, query_embedding: list[float], top_k: int):
        q_tokens = TOKEN_PATTERN.findall(query.lower())
        # For sub-query "gemini free tier":
        # q_tokens = ["gemini", "free", "tier"]
        q_set = set(q_tokens)

        # BM25 scores each chunk for "gemini free tier"
        scores = self._bm25.get_scores(q_tokens)
        # scores[i] = BM25 score of chunk i for this query
        # Chunk containing Q3 (which has "free tier", "pay-as-you-go", "gemini")
        # will score high because it contains multiple query terms.

        # Sort by score descending, keep top_k
        order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]

        # Drop chunks with zero overlap (BM25 score > 0 but no shared terms is impossible,
        # but we also explicitly filter for literal term overlap)
        kept = [i for i in order if q_set & set(TOKEN_PATTERN.findall(self._chunks[i].text.lower()))]

        # Small-corpus correction: IDF can be negative if a term appears in most chunks.
        # Min-max normalise kept scores to [0,1]. Floor the best hit at BM25_FLOOR_SCORE (0.5)
        # so even a single-chunk corpus produces a "relevant" score.
        lo = min(scores[i] for i in kept)
        hi = max(scores[i] for i in kept)
        span = (hi - lo) or 1.0
        out = []
        for i in kept:
            norm = (scores[i] - lo) / span
            norm = max(norm, BM25_FLOOR_SCORE) if scores[i] == hi else norm
            out.append(RetrievedChunk(
                chunk=self._chunks[i],
                score=norm,
                doc_title=..., doc_uri=...
            ))
        return out
```

**Step 8b — Vector Retrieval**
```python
# app/infrastructure/retrieval/vector_retriever.py
import numpy as np

class VectorRetriever:
    def __init__(self, store: IKnowledgeStore) -> None:
        self._chunks = [c for c in store.all_chunks() if c.embedding]
        # Stack all embeddings into a matrix: shape (num_chunks, 256)
        m = np.array([c.embedding for c in self._chunks], dtype=float)
        # L2-normalise each row so dot product = cosine similarity
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self._matrix = m / norms   # shape: (num_chunks, 256)

    def retrieve(self, *, query: str, query_embedding: list[float], top_k: int):
        q = np.array(query_embedding, dtype=float)
        q = q / (np.linalg.norm(q) or 1.0)   # ensure unit vector

        # Single matrix-vector multiplication: computes cosine similarity
        # between query and ALL chunks simultaneously.
        # sims[i] = cosine_similarity(q, self._matrix[i])
        sims = self._matrix @ q   # shape: (num_chunks,)

        top = np.argsort(-sims)[:top_k]   # indices of top_k highest similarities
        return [
            RetrievedChunk(chunk=self._chunks[i], score=float(sims[i]), ...)
            for i in top if float(sims[i]) > 0
        ]
```

**Step 8c — Hybrid Fusion (per sub-query)**
```python
# app/infrastructure/retrieval/hybrid_retriever.py
from app.constants import HYBRID_POOL_MULTIPLIER

class HybridRetriever:
    def retrieve(self, *, query: str, query_embedding: list[float], top_k: int):
        pool = top_k * HYBRID_POOL_MULTIPLIER   # fetch 2× from each to allow fusion
        b = self._bm25.retrieve(query=query, query_embedding=query_embedding, top_k=pool)
        v = self._vector.retrieve(query=query, query_embedding=query_embedding, top_k=pool)

        # Merge by chunk ID, weight scores
        fused: dict[str, RetrievedChunk] = {}
        for rc in b:
            fused[rc.chunk.id] = rc.model_copy(update={"score": self._wb * rc.score})
            # self._wb = bm25_weight = 0.4

        for rc in v:
            if rc.chunk.id in fused:
                # Chunk found by both: ADD the weighted vector score
                fused[rc.chunk.id].score += self._wv * rc.score
                # self._wv = vector_weight = 0.6
            else:
                # Chunk found only by vector: only vector contribution
                fused[rc.chunk.id] = rc.model_copy(update={"score": self._wv * rc.score})

        return sorted(fused.values(), key=lambda r: r.score, reverse=True)[:top_k]
```

**Step 8d — Multi-Query Merge (for comparative questions)**
```python
# app/application/pipeline.py — inside _retrieve_rerank()
if sub_queries:
    merged: dict[str, RetrievedChunk] = {}
    per_q = max(fetch_k // len(sub_queries) + 2, 4)   # = max(15//2+2, 4) = 9

    for sq in sub_queries:
        # Sub-query 1: "gemini free tier"
        # Sub-query 2: "pay-as-you-go tier"
        sq_emb = self._embedder.embed([sq])[0]
        sq_cands = retriever.retrieve(query=sq, query_embedding=sq_emb, top_k=per_q)
        sq_ranked = self._reranker.rerank(query=sq, candidates=sq_cands, top_n=per_q)

        for rc in sq_ranked:
            if rc.chunk.id not in merged or rc.score > merged[rc.chunk.id].score:
                # Keep the highest score this chunk achieved across all sub-queries
                merged[rc.chunk.id] = rc

    # Final merge: sort by max score, keep top_n
    ranked = sorted(merged.values(), key=lambda r: r.score, reverse=True)[:top_n]
```

### Data Transformation
```
Input: sub_queries = ["gemini free tier", "pay-as-you-go tier"], top_k=15

Sub-query 1 BM25 scores ("gemini free tier"):
  Chunk(Q3: "free tier vs pay-as-you-go")  → BM25 = 1.00 (highest, hits all 3 query terms)
  Chunk(Q6: "gemini flash vs pro")          → BM25 = 0.45 (hits "gemini", "tier")
  Chunk(Q72: "context caching")             → BM25 = 0.20

Sub-query 1 Vector scores ("gemini free tier"):
  Chunk(Q3)  → cosine = 0.48
  Chunk(Q5)  → cosine = 0.31
  ...

Sub-query 1 Hybrid fusion (Q3):
  score = 0.4 × 1.00 + 0.6 × 0.48 = 0.40 + 0.29 = 0.69

Sub-query 2 ("pay-as-you-go tier") also finds Q3:
  score = 0.4 × 0.90 + 0.6 × 0.51 = 0.36 + 0.31 = 0.67

After merge: Q3 keeps max(0.69, 0.67) = 0.69

Top candidates before reranking:
  [Q3: 0.69, Q2: 0.38, Q5: 0.35, Q6: 0.31, ...]
```

### Best Practices
- **Build the retriever once per request, not per sub-query.** EKIP constructs `BM25Retriever` and `VectorRetriever` once, then reuses them for each sub-query and the optional CRAG rewrite. Building per-sub-query would tokenise the corpus N times unnecessarily.
- **Never use only one retrieval method in production.** BM25 alone misses paraphrase; vector alone (especially with a weak embedder) is noisy. Hybrid is always better.
- **Tune weights per domain.** The default (40% BM25, 60% vector) works well for mixed prose. For highly technical content with precise terminology, increase BM25 weight. For conversational or paraphrase-heavy content, increase vector weight.

---

## Step 9 — Reranking

### What happens
Retrieval casts a wide net (top 15 candidates). Reranking applies a more precise (but still cheap) scoring function to select the best `top_n` (8 in this case) to pass to the LLM.

**Reranking** is a second-pass scoring step. It takes retrieval's rough scores and re-scores candidates with a more nuanced signal.

EKIP's reranker blends the retrieval score with **query-term coverage**: what fraction of meaningful query terms appear literally in the chunk?

### Why this step exists
Retrieval scores are approximate. A chunk that contains "tier" many times in an unrelated context might score higher than a chunk that contains "free tier vs pay-as-you-go" exactly. Coverage provides a complementary signal: if the chunk shares the query's vocabulary precisely, it's almost certainly relevant.

### Input
```python
query = "gemini free tier"  # (per sub-query — reranking is per-sub-query here)
candidates = [
    RetrievedChunk(Q3_chunk, score=0.69),
    RetrievedChunk(Q2_chunk, score=0.38),
    # ... 13 more ...
]
top_n = 8
```

### Output
```python
ranked = [
    RetrievedChunk(Q3_chunk,  score=0.801),   # ← new blended score
    RetrievedChunk(Q6_chunk,  score=0.532),
    RetrievedChunk(Q2_chunk,  score=0.441),
    # ... 5 more ...
]
# ranked[0].score = 0.801 is the "support" score the CRAG gate will read
```

### Code — `app/infrastructure/retrieval/lexical_reranker.py`
```python
from app.constants import (
    MIN_WORD_LEN, RERANK_COVERAGE_WEIGHT, RERANK_SCORE_WEIGHT,
    STOP_WORDS_RERANK, TOKEN_PATTERN
)

class LexicalReranker:
    def __init__(self, score_weight=RERANK_SCORE_WEIGHT,
                       coverage_weight=RERANK_COVERAGE_WEIGHT):
        self._score_w    = score_weight     # = 0.5 (from config)
        self._coverage_w = coverage_weight  # = 0.5 (from config)

    def rerank(self, *, query: str, candidates, top_n: int):
        # Extract meaningful query terms (not stopwords, not short tokens)
        q_terms = {
            w for w in TOKEN_PATTERN.findall(query.lower())
            if w not in STOP_WORDS_RERANK and len(w) >= MIN_WORD_LEN
        }
        # For "gemini free tier": q_terms = {"gemini", "free", "tier"}

        if not q_terms:
            return candidates[:top_n]   # no terms to measure → use retrieval order

        rescored = []
        for rc in candidates:
            # Get all tokens in the chunk text
            terms = set(TOKEN_PATTERN.findall(rc.chunk.text.lower()))

            # Coverage: fraction of query terms that appear in this chunk
            coverage = len(q_terms & terms) / len(q_terms)
            # For Q3 chunk (which contains "free", "tier", "gemini"):
            # q_terms & terms = {"gemini", "free", "tier"} → coverage = 3/3 = 1.0

            # Blended score: 50% retrieval + 50% coverage
            blended = round(
                self._score_w * rc.score + self._coverage_w * coverage, 4
            )
            # Q3: 0.5 × 0.69 + 0.5 × 1.0 = 0.345 + 0.500 = 0.845

            # CRITICAL: write the blended score BACK into the chunk.
            # Every downstream component (CRAG gate, confidence gate) reads
            # RetrievedChunk.score. The reranker is the last one to write it.
            rescored.append(rc.model_copy(update={"score": blended}))

        rescored.sort(key=lambda r: r.score, reverse=True)
        return rescored[:top_n]
```

### Data Transformation
```
Input scores  (hybrid retrieval): Q3=0.69, Q2=0.38, Q6=0.31, ...
Coverage scores (per sub-query "gemini free tier"):
  Q3: contains "gemini", "free", "tier" → 3/3 = 1.0
  Q2: contains "tier" but not "free" or "gemini" → 1/3 = 0.33
  Q6: contains "gemini", "tier" but not "free" → 2/3 = 0.67

Blended scores (0.5 × retrieval + 0.5 × coverage):
  Q3: 0.5×0.69 + 0.5×1.0  = 0.845   ← clear winner
  Q6: 0.5×0.31 + 0.5×0.67 = 0.490
  Q2: 0.5×0.38 + 0.5×0.33 = 0.355

Top 8 after reranking:
  support = ranked[0].score = 0.845
```

### Best Practices
- **The reranker is the ranking authority.** Every score that CRAG, confidence gate, and the final `Answer.confidence` reads is the reranker's blended score — not the raw retrieval score. Design it carefully.
- **Production upgrade:** Replace `LexicalReranker` with a cross-encoder model (`cross-encoder/ms-marco-MiniLM-L-6-v2`). Cross-encoders jointly encode the query and chunk together, producing dramatically more accurate relevance scores. The `IReranker` interface is already defined — it's a one-file swap.
- **Common mistake:** Reranking with the full 30-word query when you've retrieved per sub-query. EKIP reranks each sub-query's results against *that sub-query* — "gemini free tier" — so coverage scores are fair (3/3 match). Reranking against the full query ("what is the difference between...") would dilute coverage to 3/10.

---

## Step 10 — CRAG Support Check

### What happens
**CRAG (Corrective RAG)** evaluates whether the retrieval results actually support the query well enough to be worth sending to the LLM. If not, it rewrites the query and retrieves again (capped at 1 retry).

The primary check: `support = ranked[0].score`. If the top-ranked chunk's score is below `min_support_score` (0.35), the retrieval is considered weak and a corrective rewrite is attempted.

### Why this step exists
Imagine asking "what is the visa processing time for Mars?" against your enterprise knowledge base. Retrieval will find *something* — probably the chunk with the highest incidental overlap — but it won't be relevant. Without CRAG, that irrelevant chunk would be sent to the LLM, which would then either hallucinate or return `INSUFFICIENT_CONTEXT`. CRAG catches this earlier and more cheaply.

### Input
```python
support = ranked[0].score = 0.845   # from reranking
min_support_score = 0.35             # from config.yaml → crag.min_support_score
max_rewrites = 1                     # from config.yaml → crag.max_rewrites
rewrites = 0
```

### Output
```python
# 0.845 ≥ 0.35 → PASS on first attempt → no rewrite needed
rewrites = 0
timings["rewrites"] = 0
# Continue with retrieved = top 8 chunks
```

**What the rewrite looks like when CRAG fires:**
```python
# For a weak query like "leave" (triggers ambiguity gate instead, but hypothetically):
support = 0.22 < 0.35  → CRAG fires

query_used = _rewrite("leave policy and accrual")
# _rewrite() strips stopwords and question words:
query_used = "leave policy accrual"    # keyword-only query
# Retrieve again with this simplified query
# This changes the BM25 surface enough to sometimes surface better chunks
```

### Code — `app/application/pipeline.py`
```python
from app.constants import STOP_WORDS_PIPELINE, TOKEN_PATTERN

@staticmethod
def _rewrite(query: str) -> str:
    """Offline, deterministic CRAG rewrite.

    Strips stopwords and short tokens to produce a keyword-focused query.
    This changes the BM25 tf-idf surface: stopwords that added IDF noise
    are removed; remaining content words often produce cleaner BM25 scores.

    Production alternative: use the LLM to paraphrase the query.
    LLM rewrites preserve intent better but cost an extra API call.
    """
    terms = [
        w for w in TOKEN_PATTERN.findall(query.lower())
        if w not in STOP_WORDS_PIPELINE and len(w) >= MIN_WORD_LEN
    ]
    return " ".join(terms) or query   # fallback: return original if all tokens stripped
```

```python
# The CRAG retry loop in pipeline.answer():
while support < self._s.crag.min_support_score and rewrites < self._s.crag.max_rewrites:
    rewrites += 1
    query_used = self._rewrite(query_used)          # deterministic keyword distillation
    rq_emb = self._embedder.embed([query_used])[0]   # embed the rewritten query
    retrieved, support = self._retrieve_rerank(
        query_used, rq_emb, timings, retriever,
        rerank_top_n=effective_top_n,
        top_k=effective_top_k,
    )
timings["rewrites"] = rewrites
```

### Best Practices
- **Cap rewrites at 1 (or at most 2).** A query that's fundamentally unanswerable from the corpus won't be fixed by repeated rewriting — each rewrite risks diverging further from intent. The `abstain_score` gate below will catch the remaining failures.
- **Monitor CRAG rewrite rate.** If >20% of queries trigger the rewrite path, your knowledge base likely has vocabulary gaps (users ask with different words than the documents use). Consider adding a synonym expansion layer or ingesting more documents.
- **LLM rewrite is better but costly.** A well-prompted LLM rewrite ("Given this knowledge base question that didn't retrieve well, rephrase it to use different vocabulary") produces better reformulations. Worth it for high-stakes enterprise applications; overkill for internal tools.

---

## Step 11 — Groundedness Check

### What happens
The second CRAG gate asks a different question: is the top-retrieved chunk actually *about* the query, or did it score well for incidental reasons?

**Groundedness** = the fraction of meaningful query terms that literally appear in the top chunk's text.

### Why this step exists
A chunk can score well on the hybrid retrieval score while being topically unrelated. For example, in a large document about LLM APIs, a chunk about "streaming endpoints" might incidentally contain "tier" and "free" but not actually discuss the tier pricing difference. The groundedness check catches this by requiring that the top chunk shares a minimum fraction of the query's core vocabulary.

### Input
```python
normalized    = "what is the difference between the gemini free tier and pay-as-you-go tier?"
retrieved     = [Q3_chunk, ...]       # top 8 from reranking
sub_queries   = ["gemini free tier", "pay-as-you-go tier"]
# For multi-topic: score against each sub-query, return the best
```

### Output
```python
grounded = 1.0   # Q3 chunk contains all meaningful terms of both sub-queries
# 1.0 > min_groundedness (0.30) → PASS
```

### Code — `app/application/pipeline.py`
```python
from app.constants import MIN_WORD_LEN, STOP_WORDS_PIPELINE, TOKEN_PATTERN

@staticmethod
def _groundedness(
    normalized: str,
    retrieved: list[RetrievedChunk],
    sub_queries: list[str] | None = None,
) -> float:
    if not retrieved:
        return 0.0

    top_terms = set(TOKEN_PATTERN.findall(retrieved[0].chunk.text.lower()))
    # Q3 chunk terms: {"fundamental", "differentiator", "tiers", "handling",
    #                   "data", "privacy", "free", "tier", "google", "reserves",
    #                   "retain", "pay", "corporate", "gemini", ...}

    # For multi-topic: check each sub-query independently, take the best score.
    # This prevents a 6-topic query (30 total terms) from scoring 5/30 = 0.17
    # on any single chunk — which would always fail the 0.30 threshold.
    queries = sub_queries if sub_queries else [normalized]
    best = 0.0

    for q in queries:
        q_terms = {
            w for w in TOKEN_PATTERN.findall(q.lower())
            if w not in STOP_WORDS_PIPELINE and len(w) >= MIN_WORD_LEN
        }
        # Sub-query "gemini free tier" → q_terms = {"gemini", "free", "tier"}
        # top_terms contains "gemini", "free", "tier" → overlap = {"gemini", "free", "tier"}
        # coverage = 3/3 = 1.0

        if not q_terms:
            continue
        score = len(q_terms & top_terms) / len(q_terms)
        if score > best:
            best = score

    return best   # = 1.0 for our query
```

### Best Practices
- **`min_groundedness = 0.30` is conservative.** A 30% overlap is achievable even when the chunk doesn't directly answer the question. Consider raising to 0.40 or 0.50 for domains with precise vocabulary (legal, medical, finance).
- **Multi-topic groundedness must score per sub-query.** Scoring the full combined query against a single chunk will always produce diluted scores. EKIP's `sub_queries` parameter solves this.

---

## Step 12 — Building the LLM Prompt

### What happens
The retrieved and reranked chunks are assembled into a structured prompt that will be sent to the LLM. The prompt has four parts:
1. A system prompt (anti-hallucination constraints)
2. Numbered context passages from the retrieved chunks
3. The user's original question
4. A format hint derived from the query understanding

### Why this step exists
LLMs are stateless — they know nothing about your knowledge base. The prompt is the *only* mechanism for injecting your retrieved knowledge into the LLM's context. The format of this injection matters enormously: how you number passages, how you phrase the grounding instruction, and what format hint you provide all affect answer quality.

### Input
```python
question   = "What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?"
passages   = [
    "### Q3: How do the Free Tier and Pay-As-You-Go Tier differ...\n"
    "The fundamental differentiator between the tiers is the handling of data "
    "privacy. Under the Free Tier, Google reserves the right to retain user "
    "prompts, generated completions, and context history...",

    "### Q5: Can Gemini API keys be safely used within client-facing frontend...\n"
    "No. Incorporating an API key directly into frontend JavaScript frameworks...",

    # ... 6 more passages ...
]
answer_hint = "Compare gemini free tier vs pay-as-you-go tier in a structured way — "
              "cover each relevant dimension explicitly. Conclude with a clear "
              "recommendation. Cite [n]."
```

### Output
```
[System prompt]
You are an enterprise knowledge assistant. Answer ONLY using the numbered
context passages provided. Never use outside knowledge. Cite every passage
you use by its [n] marker.
When the context does not contain the answer, reply exactly: INSUFFICIENT_CONTEXT
...

[User prompt]
CONTEXT:
[1] ### Q3: How do the Free Tier and Pay-As-You-Go Tier differ regarding data
governance and model training rights?
The fundamental differentiator between the tiers is the handling of data privacy.
Under the Free Tier, Google reserves the right to retain user prompts, generated
completions, and context history. This data is reviewed by human annotators and
used to train, refine, and optimize Google's models and consumer products.
Conversely, the Pay-As-You-Go Tier operates under corporate privacy assurances.
Data submitted via a billing-enabled project is strictly isolated, never exposed
to human reviewers, and never used to train base foundational models. This
protection is critical for enterprises managing proprietary business logic or
regulated consumer data.

[2] ### Q5: Can Gemini API keys be safely used within client-facing frontend...
No. Incorporating an API key directly into frontend JavaScript frameworks...

[3] ... (6 more passages) ...

QUESTION: What is the difference between the Gemini Free Tier and Pay-As-You-Go Tier?
Response format: Compare gemini free tier vs pay-as-you-go tier in a structured
way — cover each relevant dimension explicitly. Conclude with a clear
recommendation. Cite [n].

Grounded answer:
```

### Code — `app/infrastructure/llm/grounded.py`
```python
from app.constants import INSUFFICIENT_CONTEXT

# The system prompt is the single most important piece of text in the system.
# It is NOT customised per query — it's a standing instruction to the LLM
# that applies to every request. Separating it from the user prompt (via
# systemInstruction in Gemini, or the "system" role in OpenAI-compatible APIs)
# provides structural separation that's harder to override than string concat.
SYSTEM_PROMPT = (
    "You are an enterprise knowledge assistant. Answer ONLY using the numbered "
    "context passages provided. Never use outside knowledge. "
    "Cite every passage you use by its [n] marker.\n\n"
    "When the context does not contain the answer, reply exactly: "
    f"{INSUFFICIENT_CONTEXT}\n\n"
    "When the question asks for structure, relationships, or ordering that the "
    "passages do not explicitly state: do NOT invent it. Instead write exactly "
    "'NOT IN SOURCE' for that dimension, then explain what the passages DO say "
    "about it. Partial answers with clear limitations are better than fabricated "
    "complete answers."
)

def build_prompt(question: str, passages: list[str], answer_hint: str = "") -> str:
    # Number each passage [1], [2], ... so the LLM can cite them
    ctx = "\n\n".join(f"[{i + 1}] {p}" for i, p in enumerate(passages))
    # The [n] numbering scheme MUST match what _parse_citations() expects later.
    # Changing the format here without changing citation parsing breaks citations.

    hint_line = f"\nResponse format: {answer_hint}" if answer_hint else ""

    return (
        f"CONTEXT:\n{ctx}"
        f"\n\nQUESTION: {question}"
        f"{hint_line}"
        f"\n\nGrounded answer:"
    )
    # "Grounded answer:" is the generation prefix — it primes the LLM to
    # begin its answer immediately without preamble like "Sure, I'll help..."
```

### Best Practices
- **Use a structural system prompt, not concatenation.** Gemini's `systemInstruction` and OpenAI's `"role": "system"` both give the system prompt higher weight and make it harder for user input to override. String concatenation ("You are... [user question here]...") is weaker and more susceptible to prompt injection.
- **Number passages, don't label them.** `[1]` is easier for the LLM to cite inline than `[Source: hr-policy.md, chunk 3]`. Keep it short.
- **The answer hint is per-query, not global.** Generic global prompts like "always use bullet points" conflict with question types that need tables or prose. Per-query hints, derived from query understanding, are always more accurate.
- **Common mistake:** Sending too many passages. 8 passages × 280 chars = ~2240 chars of context. That's fine. 25 passages × 800 chars = 20,000 chars — you start paying for tokens you don't need, and the LLM's attention dilutes across too many sources.

---

## Step 13 — LLM Generation

### What happens
The assembled prompt is sent to the LLM API (Gemini in this case). The LLM reads the context passages and generates an answer constrained to those passages. This is the most expensive step — ~2000ms and fractions of a cent per call.

### Why this step exists
Retrieval found *which* passages are relevant. Generation *synthesises* those passages into a coherent, human-readable answer. For a comparative question, the LLM can extract the key differences from Q3 and format them clearly — something that lexical search alone cannot do.

### Input (to Gemini API)
```json
{
  "systemInstruction": {
    "parts": [{"text": "You are an enterprise knowledge assistant..."}]
  },
  "contents": [{
    "role": "user",
    "parts": [{
      "text": "CONTEXT:\n[1] ### Q3: How do the Free Tier...\n\nQUESTION: What is the difference...\nResponse format: Compare...\n\nGrounded answer:"
    }]
  }],
  "generationConfig": {
    "temperature": 0.0,
    "maxOutputTokens": 1024
  }
}
```

**Why `temperature: 0.0`?**
Temperature controls randomness. At 0.0, the model always picks the highest-probability next token — making responses deterministic and factual. This is correct for a knowledge retrieval system: you want the same question to always produce the same answer from the same context, not creative variations.

### Output (from Gemini)
```
The Gemini Free Tier and Pay-As-You-Go Tier differ primarily in **data privacy**:

**Free Tier**
- Google retains your prompts, completions, and conversation history [1].
- This data is reviewed by human annotators [1].
- It is used to train and improve Google's models [1].

**Pay-As-You-Go Tier**
- Data is strictly isolated — never seen by human reviewers [1].
- Your prompts and responses are never used to train any models [1].
- Requires a billing-enabled Google Cloud project [1].

**Recommendation:** For any enterprise application handling proprietary business
logic, internal data, or regulated information (PII, financial, medical), the
Pay-As-You-Go Tier is required. The Free Tier is appropriate only for
personal experimentation or public-data applications where training-data
contribution is acceptable.
```

### Code — `app/infrastructure/llm/gemini_llm.py`
```python
import json, urllib.error, urllib.request
from app.constants import ERROR_DETAIL_MAX_CHARS, INSUFFICIENT_CONTEXT

class GeminiLLM:
    def generate(self, *, system: str, prompt: str, temperature: float) -> str:
        url = f"{self._base_url}/models/{self._model}:generateContent"

        body = json.dumps({
            # systemInstruction receives higher weight than user content in Gemini.
            # This is the structural grounding mechanism.
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,          # 0.0 = deterministic
                "maxOutputTokens": self._max_tokens, # 1024 cap
            },
        }).encode()

        req = urllib.request.Request(
            url, data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,  # key in header, NOT in URL
                # Placing the key in the URL risks it appearing in access logs.
                # Header transport is the correct pattern.
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            # Capture limited detail — avoid logging full error bodies
            # which may contain sensitive information from Gemini's servers.
            detail = exc.read().decode("utf-8", "ignore")[:ERROR_DETAIL_MAX_CHARS]
            raise RuntimeError(f"Gemini HTTP {exc.code}: {detail}") from exc

        return self._extract_text(data)

    @staticmethod
    def _extract_text(data: dict) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            return INSUFFICIENT_CONTEXT  # model refused or produced no output
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        return text or INSUFFICIENT_CONTEXT
```

### Data Transformation
```
Input:  2200-character prompt (system + context + question + hint)
After:  ~280-word structured comparison answer with [1] citations
Time:   ~1987ms (dominated by Gemini network latency)
Cost:   ~$0.0003 (at gemini-2.5-flash pricing)
```

### Best Practices
- **Always use the `system` role or `systemInstruction`.** Structural separation of grounding constraints from user input is safer than string concatenation.
- **`temperature: 0.0` for factual retrieval, never higher.** Higher temperatures produce creative variations of the answer — the opposite of what you want for grounded knowledge retrieval.
- **Implement retry with exponential backoff for HTTP 429.** Gemini and Groq both rate-limit. A naive retry loop that fires immediately makes the problem worse (thundering herd). Back off: 1s, 2s, 4s, 8s with ±500ms jitter.
- **Log `query_id` and `llm_ms` for every call.** When users report wrong answers, you need to correlate the user's question to the exact LLM call, the passages sent, and the response received.

---

## Step 14 — Post-Generation Gates

### What happens
Two final checks run on the generated text before it's returned:
1. **INSUFFICIENT_CONTEXT sentinel check** — did the LLM signal it couldn't answer from the context?
2. **Confidence gate** — is the final retrieval support score high enough to trust this answer?

### Why these steps exist
The LLM is the last line of defence. Even if retrieval found plausible passages and groundedness passed, the LLM may determine (from reading the passages) that they don't actually answer the question. The `INSUFFICIENT_CONTEXT` sentinel is the structured way for the LLM to communicate this. The confidence gate is an independent numeric check that doesn't rely on the LLM's self-assessment.

### Input
```python
text       = "The Gemini Free Tier and Pay-As-You-Go Tier differ primarily in **data privacy**..."
support    = 0.845       # top reranked chunk score
min_confidence = 0.35   # from config.yaml → answer.min_confidence
```

### Output
```python
# Both gates pass
confidence = round(min(max(0.845, 0.0), 1.0), 3) = 0.845
# Proceed to citation parsing
```

**What abstention looks like:**
```python
# If LLM returns INSUFFICIENT_CONTEXT:
text = "INSUFFICIENT_CONTEXT"
if INSUFFICIENT_CONTEXT in text.upper():   # case-insensitive check
    return self._abstain(q, retrieved, timings, t0, analysis)
    # Answer(text="I could not find enough trusted knowledge...",
    #        confidence=0.0, abstained=True)
```

### Code — `app/application/pipeline.py`
```python
from app.constants import INSUFFICIENT_CONTEXT

# Gate 1: LLM self-reported failure
if INSUFFICIENT_CONTEXT in text.upper():
    return self._abstain(q, retrieved, timings, t0, analysis)

# Gate 2: numeric confidence check
# confidence is clamped to [0.0, 1.0] and rounded to 3 decimal places
confidence = round(min(max(support, 0.0), 1.0), 3)

if confidence < self._s.answer.min_confidence:  # 0.35
    return self._abstain(q, retrieved, timings, t0, analysis)

def _abstain(self, q, retrieved, timings, t0, analysis) -> Answer:
    return Answer(
        query_id   = q.id,
        text       = self._s.answer.refusal_text,  # configurable in config.yaml
        confidence = 0.0,
        abstained  = True,
        retrieved  = retrieved or [],    # still included for debugging
        question_type = analysis.question_type,
        timings_ms = _finalize(timings, t0),
    )
```

### Best Practices
- **Use a string sentinel, not a code.** `INSUFFICIENT_CONTEXT` is a specific string the model is instructed to return. This is more reliable than trying to classify "I don't know" answers after the fact, which requires its own ML model.
- **The confidence gate is a safety net, not the primary quality signal.** If your retrieval is working well (real embeddings, good chunking), most answers will have confidence well above 0.35. If many answers are at 0.35–0.40, your retrieval needs improvement, not a lower threshold.
- **Never lower `min_confidence` to "fix" poor answers.** Lowering the threshold makes the system answer questions it shouldn't — you're accepting hallucinations disguised as low-confidence answers. Fix the retrieval instead.

---

## Step 15 — Citation Parsing

### What happens
The LLM's response contains `[1]`, `[2]` markers where it cited context passages. These markers are extracted and mapped back to actual source documents (document title, URI, chunk ID).

### Why this step exists
Users must be able to verify the answer. Without citations, the answer is "trust me". With citations linked to document name and location, users can click through to the exact passage and verify every claim. This is the difference between a knowledge assistant and an AI that just sounds authoritative.

### Input
```python
text = "...under the Free Tier, Google reserves the right to retain user prompts [1]..."
retrieved = [Q3_chunk, Q5_chunk, Q2_chunk, ...]  # ordered list from reranking
```

### Output
```python
citations = [
    Citation(
        doc_title = "llm",
        doc_uri   = "knowledge/sources/llm.md",
        chunk_id  = "760cfce7e831..."
    )
]
# Only [1] was cited → only Q3 chunk is in citations
```

### Code — `app/application/pipeline.py`
```python
from app.constants import CITATION_PATTERN   # re.compile(r"\[(\d+)\]")

@staticmethod
def _parse_citations(text: str, retrieved: list[RetrievedChunk]) -> list[Citation]:
    # Find all [n] markers in the generated text
    idxs = {int(m) for m in CITATION_PATTERN.findall(text)}
    # For our answer: CITATION_PATTERN.findall("...retain user prompts [1]...")
    # → ["1"] → idxs = {1}

    # Map each cited index back to the passage it refers to.
    # retrieved[0] = the chunk passed as [1] in the prompt (0-indexed internally)
    chosen = [retrieved[i - 1] for i in sorted(idxs) if 1 <= i <= len(retrieved)]
    # idxs={1} → chosen = [retrieved[0]] = Q3_chunk

    if not chosen:
        # LLM produced no citations (shouldn't happen with proper prompting,
        # but defensive fallback: cite the single best passage)
        chosen = retrieved[:1]

    return [
        Citation(
            doc_title = rc.doc_title,
            doc_uri   = rc.doc_uri,
            chunk_id  = rc.chunk.id,
        )
        for rc in chosen
    ]
```

### Best Practices
- **Make citation markers part of the numbering scheme, not the content.** `[1]` is unambiguous. Do not use formats like `(Source 1)` or `^1^` — they require more complex parsing and LLMs follow them less reliably.
- **Fallback to the top chunk when no citations.** A well-grounded answer with no `[n]` markers is unusual but possible. The fallback ensures at least one source is always returned to the user.

---

## Step 16 — Semantic Cache Store

### What happens
The successful answer is stored in the cache so that similar future questions can be answered instantly without retrieval or LLM generation.

### Why this step exists
This is the "investment" that pays off the second time the question is asked. The cache store happens here — after the answer is confirmed good — not before, to avoid caching abstentions or low-confidence answers.

### Input
```python
question = "what is the difference between the gemini free tier and pay-as-you-go tier?"
q_emb    = [0.0, -0.14, 0.21, ...]   # the 256-dim vector from Step 5
scope    = "difference free gemini pay tier"   # from Step 6
answer_text = "The Gemini Free Tier and Pay-As-You-Go Tier differ primarily in **data privacy**..."
payload  = {
    "confidence": 0.845,
    "citations": [{"doc_title": "llm", "doc_uri": "...", "chunk_id": "760cfce..."}],
    "question_type": "comparative",
    "key_entities": ["gemini", "free", "tier", "pay-as-you-go"],
}
```

### Code — `app/infrastructure/cache/sqlite_cache.py`
```python
def store(self, *, question: str, embedding: list[float], scope: str,
          answer: str, payload: dict) -> None:
    self._conn.execute(
        "INSERT INTO cache(question, scope, embedding, answer, payload, created_at)"
        " VALUES(?,?,?,?,?,?)",
        (
            question,
            scope,
            json.dumps(embedding),   # 256 floats → JSON string (~1KB)
            answer,
            json.dumps(payload),
            time.time()              # Unix timestamp for TTL comparison
        ),
    )
    self._conn.commit()
```

**Why commit immediately:** SQLite's WAL mode allows concurrent reads during the commit. For a single-process application, committing immediately ensures the next request (potentially within milliseconds) sees the cached entry. Batching writes would save microseconds but risk losing the cache entry if the process crashes.

---

## Step 17 — Response Serialisation

### What happens
The internal `Answer` domain object is transformed into a JSON-serialisable dictionary, with several important omissions and transformations, and wrapped in the standard API envelope.

### Why this step exists
The internal `Answer` object contains data that should not reach the client:
- **Chunk embeddings** (256 floats per chunk × 8 chunks = 2048 floats ≈ 16KB of useless numbers)
- **Full chunk objects** with internal fields like `doc_id`, `ordinal`

The API contract exposes only what the frontend needs, in a shape that won't leak internal implementation details.

### Input (internal Answer object)
```python
Answer(
    query_id    = "a3f8d2c1b4e9...",
    text        = "The Gemini Free Tier and Pay-As-You-Go Tier differ...",
    confidence  = 0.845,
    citations   = [Citation(doc_title="llm", doc_uri="...", chunk_id="760c...")],
    retrieved   = [
        RetrievedChunk(
            chunk=Chunk(
                id="760cfce...", doc_id="abc123", ordinal=2,
                text="### Q3: How do the Free Tier...",
                embedding=[0.02, -0.11, ...]  # ← 256 floats, never sent to client
            ),
            score=0.845, doc_title="llm", doc_uri="knowledge/sources/llm.md"
        ),
        # ... 7 more ...
    ],
    cache_hit     = False,
    abstained     = False,
    question_type = "comparative",
    key_entities  = ["gemini", "free", "tier", "pay-as-you-go"],
    timings_ms    = {"cache_ms": 0.31, "retrieval_ms": 2.14, "rewrites": 0,
                     "llm_ms": 1987.42, "total_ms": 1990.85}
)
```

### Output (JSON sent to browser)
```json
{
  "ok": true,
  "data": {
    "query_id": "a3f8d2c1b4e9...",
    "text": "The Gemini Free Tier and Pay-As-You-Go Tier differ primarily in **data privacy**...",
    "confidence": 0.845,
    "cache_hit": false,
    "abstained": false,
    "clarification_needed": false,
    "clarification_questions": [],
    "citations": [
      {"doc_title": "llm", "doc_uri": "knowledge/sources/llm.md", "chunk_id": "760cfce..."}
    ],
    "sources": [
      {
        "doc_title": "llm",
        "doc_uri": "knowledge/sources/llm.md",
        "score": 0.845,
        "snippet": "### Q3: How do the Free Tier and Pay-As-You-Go Tier differ...[first 280 chars]"
      }
    ],
    "question_type": "comparative",
    "key_entities": ["gemini", "free", "tier", "pay-as-you-go"],
    "timings_ms": {"cache_ms": 0.31, "retrieval_ms": 2.14, "rewrites": 0,
                   "llm_ms": 1987.42, "total_ms": 1990.85}
  },
  "error": null
}
```

### Code — `app/api/v1/schemas.py`
```python
from app.constants import SNIPPET_MAX_CHARS  # = 280

def answer_to_dict(a: Answer) -> dict:
    return {
        "query_id":               a.query_id,
        "text":                   a.text,
        "confidence":             a.confidence,
        "cache_hit":              a.cache_hit,
        "abstained":              a.abstained,
        "clarification_needed":   a.clarification_needed,
        "clarification_questions":a.clarification_questions,
        "citations": [c.model_dump() for c in a.citations],

        # Transform RetrievedChunk → lean source view (NO embeddings)
        "sources": [
            {
                "doc_title": rc.doc_title,
                "doc_uri":   rc.doc_uri,
                "score":     rc.score,
                "snippet":   rc.chunk.text[:SNIPPET_MAX_CHARS],  # first 280 chars only
                # rc.chunk.embedding is intentionally omitted:
                # 256 floats × 8 chunks = 16KB of useless data in every response
            }
            for rc in a.retrieved
        ],

        "question_type": a.question_type,
        "key_entities":  a.key_entities,
        "timings_ms":    a.timings_ms,
    }
```

### Best Practices
- **Define explicit serialisation, never use `model.model_dump()` directly on complex objects.** `a.model_dump()` would include embeddings, internal IDs, and full chunk objects — 10–100× larger response payloads. Always define what the client should see.
- **Use `snippet[:SNIPPET_MAX_CHARS]` not the full chunk text.** 280 characters is enough for the user to recognise the source. The full 800-char chunk adds response size without user value.
- **The `ok/data/error` envelope is a contract.** Every endpoint returns this shape. The frontend can type-safely assume `body.ok` and `body.data`, and never needs special-case handling per endpoint.

---

## Final: What the User Sees

```
[Comparative]  84% confident

understood: gemini · free · tier · pay-as-you-go

The Gemini Free Tier and Pay-As-You-Go Tier differ primarily in data privacy:

Free Tier
• Google retains your prompts, completions, and conversation history.
• Data is reviewed by human annotators.
• Used to train and improve Google's models.

Pay-As-You-Go Tier
• Data is strictly isolated — never seen by human reviewers.
• Your prompts and responses are never used to train any models.
• Requires a billing-enabled Google Cloud project.

Recommendation: For any enterprise application handling proprietary business
logic, internal data, or regulated information, the Pay-As-You-Go Tier is
required. The Free Tier is appropriate only for personal experimentation.

▸ 1 source

cache: 0ms · retrieval: 2ms · llm: 1987ms · total: 1991ms
```

---

## Timing Summary

| Stage | Time | % of Total |
|---|---|---|
| Validate + normalise | < 0.1ms | 0% |
| Query understanding | 0.2ms | 0% |
| Embed query | 0.3ms | 0% |
| Cache lookup (MISS) | 0.3ms | 0% |
| Ambiguity gate | < 0.1ms | 0% |
| Retrieve + rerank | 2.1ms | 0.1% |
| CRAG + groundedness | 0.2ms | 0% |
| LLM generation (Gemini) | 1987ms | **99.8%** |
| Cache store | 0.5ms | 0% |
| Serialise | 0.1ms | 0% |
| **Total** | **~1991ms** | **100%** |

**The lesson:** Every stage before and after the LLM call is essentially free. Optimising retrieval from 2ms to 1ms saves nothing perceptible. The cache is the only meaningful latency optimisation — turning a 1991ms response into a 0.5ms response for repeat questions.

---

## Key Takeaways for an AI Architect

1. **RAG is not a single step — it's a pipeline of transformations.** Understanding each stage and what it adds (or can subtract) is what separates a working demo from a production system.

2. **Order gates by cost.** Cache → ambiguity → groundedness → LLM. Never pay for an expensive stage if a cheap stage would catch the failure.

3. **The reranker owns confidence.** Whatever it writes to `RetrievedChunk.score` is what the rest of the system trusts. Design it carefully.

4. **Embeddings are the quality ceiling.** With `HashEmbedder`, retrieval quality is bounded by token overlap. With `sentence-transformers`, it becomes semantic. This single swap has more quality impact than any other change in the system.

5. **Semantic caching is free money.** The first correct answer costs 2 seconds. Every subsequent similar question costs 0.5ms. For any knowledge base with repeated query patterns, caching pays for itself within the first day of production use.

6. **Abstention is a feature.** "I don't know" with a source link is more valuable than a confident wrong answer. Every anti-hallucination gate in this pipeline exists because confident wrongness is worse than admitted ignorance.
