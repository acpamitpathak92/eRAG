# How to read this codebase

A deep, file-by-file walk through the **backend** in the exact order it makes
sense to read it. For every file you'll get four things:

- **What it is** — one line.
- **Why it exists** — the actual design reason, not just "it's the connector layer."
- **What happens without it** — what breaks, degrades, or silently goes wrong if this file didn't exist or did the naive thing instead.
- **Worked example** — real input/output, captured by actually running this code (not invented), so you can verify it yourself.

Frontend and high-level architecture are covered in
[ARCHITECTURE.md](ARCHITECTURE.md); this file goes deeper, slower, and
backend-only. A debugging-by-symptom section is at the end.

---

## 0. Run it before reading it

```bash
cd backend
pip install -r requirements.txt
export EKIP_CONFIG_PATH=../config/config.yaml
uvicorn app.main:app --reload --port 8000
```

Every example below is real output from this exact repo, captured by running
the code against `knowledge/sources/leave_policy.md`:

```markdown
# Annual Leave Policy

Full-time employees accrue 24 days of paid annual leave per calendar year.
Leave accrues monthly at a rate of 2 days per completed month of service.

## Carry-over
Up to 5 unused leave days may be carried over into the next calendar year.
Carried-over days must be used by 31 March or they are forfeited.

## Approval
All leave requests require manager approval at least 7 days in advance.
```

Keep this fixture in mind — every "worked example" below traces what
actually happens to *this exact text* as it flows through the system.

---

## 1. `requirements.txt` — what's allowed to exist in this codebase

**What it is:** 9 dependencies, total. `fastapi`, `uvicorn`, `pydantic`,
`pydantic-settings`, `pyyaml`, `numpy`, `rank-bm25`, `pytest`, `httpx`, plus
`pypdf` (added when the PDF connector was built).

**Why it exists:** this list is a design statement as much as a dependency
list. Notice what's *not* here: no `langchain`, no `langgraph`, no
`sentence-transformers`, no `openai`/`anthropic` SDK, no `redis`, no
`sqlalchemy`/`psycopg`. Every external call (Gemini, Qwen, SharePoint,
GitLab) is hand-written against stdlib `urllib`, not an SDK. This is a
deliberate "minimum dependency surface" choice — fewer things that can have
breaking version changes, fewer transitive vulnerabilities, and it forces
every integration to be readable in one file instead of hidden inside an
SDK's abstraction.

**What happens without this discipline:** the moment you `pip install
langchain` or `openai`, you inherit *their* abstractions (chains, agents,
client objects with their own retry/auth logic) and the system stops being
"read four files and you understand the whole request path" — you'd need to
also understand the SDK's internals to know what a call actually does.

**Worked example:** `gemini_llm.py` makes a real HTTPS call to Google's API
using nothing but `json` + `urllib.request` — 30 lines, fully readable,
versus what the equivalent `google-generativeai` SDK call would hide from
you (retry logic, request signing, response parsing you can't see).

---

## 2. `.env` / `.env.example` — secrets never touch the files you read

**What it is:** `EKIP_CONFIG_PATH`, and (commented out by default)
`GEMINI_API_KEY`, `GITLAB_TOKEN`, `SHAREPOINT_CLIENT_SECRET`,
`EKIP_LLM__PROVIDER`.

**Why it exists:** every secret in this system lives in exactly one place —
an environment variable loaded from `.env` — and every *non-secret* config
value (model name, base URL, timeouts) lives in a YAML file that's safe to
commit. This split is enforced structurally: `GeminiCfg`, `SharePointCfg`,
`GitLabCfg` in `config.py` literally have no field for the secret — there is
no `client_secret: str` attribute to accidentally `git add`.

**What happens without it:** if API keys lived in `config.yaml` instead,
the first `git commit -A` after configuring Gemini would push your key to
whatever remote the repo is on. This isn't hypothetical — it's the single
most common real-world leak vector for hobby/internal tools.

**Worked example:** `config/providers/gemini.yaml` has `model`, `base_url`,
`timeout_seconds`, `max_output_tokens` — zero secrets, fine to commit.
`GEMINI_API_KEY` only ever appears as `os.environ.get("GEMINI_API_KEY", "")`
in `container.py` — grep the whole repo for `GEMINI_API_KEY` and that's the
only place it's read, never written or logged.

---

## 3. `app/domain/models.py` — the nouns everything else speaks in

**What it is:** 7 Pydantic models, no logic: `Chunk`, `KnowledgeDocument`,
`RetrievedChunk`, `Citation`, `Query`, `Answer`, `KnowledgeUpdateProposal`.

**Why it exists:** every other file in the backend imports from here instead
of passing around raw dicts. This is the **vocabulary contract** — when
`pipeline.py` says `retrieved: list[RetrievedChunk]`, every file that reads
or writes that variable agrees on exactly what fields exist (`chunk`,
`score`, `doc_title`, `doc_uri`), because Pydantic validates it. There is no
folder/file named "domain" by accident — this is Domain-Driven Design's
core idea: the business vocabulary is isolated from any framework or
infrastructure concern (no FastAPI import here, no SQL, no HTTP).

**What happens without it:** if every layer passed around `dict`, you'd get
`KeyError` at runtime instead of a validation error at the boundary, typos
in field names (`rc["score"]` vs `rc["scroe"]`) would fail silently or
crash deep in unrelated code, and there would be no single place to look up
"what fields does a retrieved chunk actually have."

**Worked example — `Answer`, the most important model:**

```python
class Answer(BaseModel):
    query_id: str
    text: str
    confidence: float
    citations: list[Citation] = Field(default_factory=list)
    retrieved: list[RetrievedChunk] = Field(default_factory=list)
    cache_hit: bool = False
    abstained: bool = False
    clarification_needed: bool = False
    clarification_questions: list[str] = Field(default_factory=list)
    timings_ms: dict = Field(default_factory=dict)
```

Real instance, captured by actually running the pipeline against the leave
policy fixture above with the question *"How many annual leave days do
full-time employees get?"*:

```
text         = "Full-time employees accrue 24 days of paid annual leave per calendar year [1]."
confidence   = 0.703
citations    = [Citation(doc_title='leave', chunk_id='760cfce7e831...', ...)]
cache_hit    = False
abstained    = False
timings_ms   = {'cache_ms': 0.16, 'retrieval_ms': 1.01, 'rewrites': 0, 'llm_ms': 2004.96, 'total_ms': 2007.02}
```

Every later stage you read (cache, retrieval, generation, the API layer) is
just "something that builds one of these."

---

## 4. `app/domain/ports.py` — the seams where you can swap implementations

**What it is:** 7 `Protocol` classes (structural interfaces) — no
implementation, just method signatures: `ILLMProvider`, `IEmbeddingProvider`,
`IKnowledgeStore`, `ISemanticCache`, `IRetriever`, `IReranker`, `IConnector`.

**Why it exists:** this is the **Dependency Inversion Principle** made
concrete. `pipeline.py` is typed against `ILLMProvider`, never against
`GeminiLLM` directly — so the pipeline's code is *physically incapable* of
depending on Gemini-specific behavior. A `Protocol` (vs. an `abc.ABC` base
class) means a class doesn't even need to inherit from anything — `StubLLM`,
`QwenLLM`, and `GeminiLLM` all satisfy `ILLMProvider` purely by having a
matching `generate()` method (structural typing, "if it walks like a duck").

**What happens without it:** if `pipeline.py` imported `GeminiLLM` directly
and called `gemini_client.generate(...)`, swapping to Qwen would mean
editing the pipeline's source code, re-testing the *entire* pipeline (not
just the LLM call), and any future provider needs the same surgery. With the
port, `container.py` is the *only* file that ever names a concrete LLM
class — `pipeline.py` hasn't changed once across three LLM providers being
added.

**Worked example — why exactly 7 ports, not more:** the doc comment in this
file explicitly says logging and configuration are **not** abstracted
behind a port: "nobody swaps them, and an indirection layer would buy
nothing but ceremony." That's the test for whether something deserves a
port here: *is there a real, present-day reason to swap this implementation?*
Logging will always be stdlib `logging` in this project — wrapping it in an
`ILogger` port would be pure speculative generality.

---

## 5. `app/config.py` — one typed object, env beats YAML beats defaults

**What it is:** Pydantic `Settings` model (nested `*Cfg` classes per
section) loaded from `config.yaml` + `config/providers/*.yaml` + env vars.

**Why it exists:** "every tunable lives in one typed place" — no file
anywhere else in the backend calls `os.environ.get(...)` for a *tunable*
(only for *secrets*, see §2). This means `crag.min_support_score` has one
canonical type (`float`), one canonical default (`0.35`), and Pydantic
validates it at startup — a typo like `min_suport_score` in YAML is silently
ignored (`extra="ignore"`), not silently misread as a string.

**What happens without it:** scattered `os.environ.get("THRESHOLD", "0.35")`
calls across multiple files would mean (a) no single source of truth for
defaults, (b) string-vs-float bugs (`"0.35" < someFloat` is a `TypeError`
in Python 3, but in looser config systems this kind of thing silently does
the wrong comparison), and (c) no way to know what's configurable without
grepping the entire codebase for `os.environ`.

**Worked example — precedence in action:** set `EKIP_CRAG__ABSTAIN_SCORE=0.05`
as an environment variable. Even though `config.yaml` says `abstain_score:
0.20`, the running `Settings.crag.abstain_score` will be `0.05` — verified by
the custom `_YamlSource`, which is explicitly ordered *after* `env_settings`
in `settings_customise_sources`:

```python
return (init_settings, env_settings, dotenv_settings,
        _YamlSource(settings_cls), file_secret_settings)
```

This is also why `_load_dotenv` uses `setdefault` (not overwrite) — a real
shell-exported env var must always beat `.env`, never the other way around.

---

## 6. `app/container.py` — the one file allowed to say "new GeminiLLM()"

**What it is:** `Container.__init__` builds, in order: embedder → store →
cache → reranker → llm → connectors → ingestion service. `get_container()`
is an `@lru_cache` singleton — one per process.

**Why it exists:** this is the **Composition Root** pattern. Every other
file receives its dependencies through constructor parameters typed as
ports (§4); this file is where the actual decision "which concrete class
implements this port, based on config" gets made — exactly once, in exactly
one place.

**What happens without it:** if `pipeline.py` itself contained `if
settings.llm.provider == "gemini": llm = GeminiLLM(...)`, that branching
logic would be duplicated (or drift out of sync) anywhere else a provider
needs to be chosen — and `pipeline.py` would need to import every concrete
LLM/embedder/store class, defeating the whole point of the ports in §4.

**Worked example — the graceful-fallback branch, the most important 6 lines
in this file:**

```python
if provider == "gemini":
    try:
        g = self.settings.gemini
        return GeminiLLM(api_key=os.environ.get("GEMINI_API_KEY", ""), ...)
    except Exception as exc:
        log.warning("Gemini init failed (%s); falling back to StubLLM.", exc)
return StubLLM()
```

Run this for real: set `EKIP_LLM__PROVIDER=gemini` but leave `GEMINI_API_KEY`
unset. `GeminiLLM.__init__` raises `ValueError("Gemini API key is
required...")`, the `except` catches it, logs a `WARNING`, and
`Container.llm` ends up being a `StubLLM` instance — the **whole app keeps
working**, just with weaker answers. This is exactly why
`GET /api/v1/config` reports both `llm_configured` (`"gemini"`) and
`llm_active` (`"StubLLM"`) — so this fallback is never invisible to whoever
is debugging "why are my answers worse than expected."

---

## 7. `app/application/chunking.py` — turning one big text into retrievable pieces

**What it is:** `chunk_text()` — paragraph-aware windowing, target size 800
characters, 120-character overlap on the fallback path.

**Why it exists:** retrieval (BM25, vector similarity) and LLM context
windows both work on small pieces of text, not whole documents — a
200-page PDF can't be stuffed into one prompt, and BM25 scoring an entire
document against a 5-word question is too coarse to find the one relevant
paragraph. Chunking is what makes "find the relevant part" possible at all.
**Why paragraph-aware** rather than a blind character cut: cutting at a
fixed character count would slice a sentence in half (e.g. "Full-time
employees accrue 24 days of paid annual leave per cal|endar year" — split
exactly at char 800 regardless of what's there), destroying the very
information you're trying to retrieve.

**What happens without it (naive fixed-size chunking):** imagine a 1600-char
document chunked blindly every 800 characters with no paragraph awareness.
If the sentence "Full-time employees accrue 24 days of paid annual leave"
straddles the 800-character boundary, you get one chunk ending in "...accrue
24 days of paid annual" and the next starting "leave per calendar year...".
Neither chunk contains the complete fact — BM25 keyword matching and the
embedder both see two incomplete fragments instead of one coherent claim,
and retrieval quality drops accordingly. **What happens without the overlap
fallback for an oversized paragraph:** without it, a single 3000-character
paragraph would either become one giant chunk (defeating the purpose of
chunking — too much irrelevant text diluting the relevance score) or get
hard-cut with zero overlap, risking the same boundary-slicing problem at the
chunk seams.

**Worked example — real output on the leave-policy fixture:**

```python
>>> chunk_text(doc_id="demo", text=open("leave_policy.md").read(), chunk_size=800, overlap=120)
[Chunk(ordinal=0, text="# Annual Leave Policy\n\nFull-time employees accrue 24 days...")]
# 1 chunk, 412 characters — the whole document fits under chunk_size, so
# nothing gets split at all. Splitting only kicks in once content exceeds it.
```

To see the overlap path, imagine the same policy document with the
"Carry-over" section's paragraph alone stretched to 950 characters (over the
800-char ceiling, all one paragraph with no blank line to break on): the
algorithm enters the `if len(p) > chunk_size` branch and slices it into
windows starting at `0` and at `800 - 120 = 680`, so the 120 characters from
position 680–800 appear in *both* resulting chunks — meaning a fact written
right at that boundary still appears whole in at least one chunk, instead of
being severed.

---

## 8. `app/application/ingestion.py` — connector → chunk → embed → store, idempotently

**What it is:** `IngestionService.ingest_uri()` — finds a connector that
handles the URI, loads it into `KnowledgeDocument`(s), chunks + embeds each,
stores them, invalidates the cache if anything actually changed.

**Why it exists:** this is the only file that knows the *full* ingestion
sequence — connectors don't know about chunking, chunking doesn't know
about embeddings, the store doesn't know about any of the above. Centralizing
the sequence here means adding a new connector (PDF, GitLab, SharePoint)
required writing *only* the connector — zero changes to this file, because
every connector returns the same `KnowledgeDocument` shape.

**What happens without the idempotency check (`_process`):** re-ingesting
the same unchanged file (e.g. a cron job that re-syncs a GitLab wiki nightly)
would re-chunk, re-embed, and re-store identical content every single run —
wasted CPU on re-embedding, and every doc's `version` number climbing
forever even though nothing changed, making "what actually changed
recently" impossible to answer from version history alone.

**Worked example — the idempotency logic, byte for byte:**

```python
existing = self._store.get(doc.id)
if existing and existing.content_hash == doc.content_hash:
    doc.version = existing.version
    doc.chunks = existing.chunks
    return False                      # no-op: nothing re-embedded, cache untouched
if existing:
    doc.version = existing.version + 1
```

Run `ingest_uri("leave_policy.md")` twice in a row: first call computes
`content_hash` (a SHA-256 of the cleaned text), chunks it, embeds it, stores
it as `v1`, returns `True` (changed). Second call computes the *same*
`content_hash` (the file didn't change), the `if` matches, and it returns
`False` immediately — no embedding work happens, and critically,
`self._cache.invalidate_all()` is **not** called, so your warmed semantic
cache survives a no-op re-sync. Now edit one word in the file and re-ingest:
the hash differs, `version` becomes `v2`, a *new* `v2.json` file is written
(the old `v1.json` is never deleted — see §13), and the cache **is**
invalidated, because stale answers from the old wording must not survive a
real content change.

---

## 9. `app/infrastructure/embeddings/hash_embedder.py` — embeddings without a model

**What it is:** `HashEmbedder.embed()` — tokenize, hash each token into one
of 256 dimensions with a `+1`/`-1` sign, L2-normalize.

**Why it exists:** the whole pipeline (vector retrieval *and* the semantic
cache) needs *some* numeric vector per piece of text to compute similarity.
A real embedding model (`sentence-transformers`) needs a multi-hundred-MB
download and meaningfully more CPU/GPU per call. `HashEmbedder` lets the
*entire* system — ingestion, retrieval, caching, the demo, the test suite —
run with zero network access and zero model weights. This is what makes
`python -m pytest tests/` work on a fresh clone with no setup beyond `pip
install`.

**What happens without any embedder at all:** `VectorRetriever` would have
nothing to compute cosine similarity against, and the semantic cache (which
keys lookups partly on embedding cosine similarity — see §11) couldn't tell
"is this question close enough to a cached one" without falling back to
exact string matching, which would make the cache nearly useless (every
rephrasing of the same question would miss).

**What happens because it's *this specific, weak* embedder instead of a real
one:** two sentences that mean the same thing but share no literal words
("staff time off" vs. "employee leave") get embeddings with almost no
relationship to each other, because the hashing trick only captures literal
token identity, not meaning. This is *exactly* why `LexicalReranker` (§10)
exists — it doesn't trust the embedding score alone.

**Worked example — real hash values, computed from this exact code:**

```
token "leave"   -> md5 hash -> index 56,  sign -1.0
token "annual"  -> md5 hash -> index 16,  sign -1.0
token "chatbot" -> md5 hash -> index 128, sign -1.0
```

The text "Full-time employees accrue 24 days of paid annual leave" becomes a
256-length vector that is mostly zero, with `-1` (then L2-normalized) at
indices 56 and 16 (among others, one per token) — adjusted by collisions
from any *other* word in this corpus that happens to also hash to 56 or 16.
That collision risk is the literal mechanism by which this embedder is
"approximately bag-of-words, with noise" rather than "weak but precise."

---

## 10. `app/infrastructure/retrieval/` — finding the right chunks

Three files behind one `IRetriever` port, chosen by `retrieval.strategy`.

### 10a. `bm25_retriever.py` — lexical (keyword) search

**Why it exists:** keyword search is the thing that *just works* even with
a weak embedder — if the question says "annual leave" and a chunk contains
"annual leave," BM25 will rank it highly regardless of embedding quality.
It's also what makes exact terminology (policy names, product codes, error
messages) reliably findable — vector similarity can miss exact-string
matches that don't carry much "semantic" weight but matter enormously
(e.g. searching for an exact error code).

**What happens without the small-corpus correction in this file:** raw
BM25's IDF term can go *negative* for words that appear in most documents of
a small corpus (this whole demo corpus is 3 files) — a relevant chunk could
get a negative score and be ranked *below* an irrelevant one, or worse, the
top "support" score CRAG reads (§12) could come back negative, instantly
tripping the abstain gate on a perfectly answerable question. The code
explicitly normalizes scores to `[0, 1]` and floors the single best
small-corpus hit at `0.5` specifically to prevent that failure mode.

**Worked example:** querying "How many annual leave days do full-time
employees get?" against the leave-policy chunk, BM25 finds literal overlap
on "annual," "leave," "days," "employees" — every one of those words is
*in* the chunk verbatim, so it scores highly and survives the "must share at
least one query term" filter (`q_set & set(_tok(...))`).

### 10b. `vector_retriever.py` — semantic (embedding) search

**Why it exists:** catches questions that don't share exact words with the
source ("time off" vs. "leave") — in principle. With a real embedder this is
the workhorse; with `HashEmbedder` it mostly just reinforces BM25's findings
since both ultimately key off literal tokens.

**What happens without it:** `retrieval.strategy: bm25` (pure keyword) would
miss any genuinely paraphrased question — a real risk once a real embedding
model is configured and users stop phrasing questions in the document's
exact vocabulary.

### 10c. `hybrid_retriever.py` — the default, fusing both

**Why it exists:** neither signal alone is reliable — BM25 misses paraphrase,
vector similarity (especially with the hash embedder) is noisy. Fusing them
with weights (`0.4` BM25 / `0.6` vector by default) means a chunk that's
strong on *either* signal still surfaces, and a chunk strong on *both* ranks
highest.

**What happens without fusion (picking just one):** you inherit that one
retriever's specific blind spot with no compensation — pure BM25 misses
paraphrase, pure vector (with this embedder) is noisy and non-obvious to
debug, since "why didn't it find this chunk" has no keyword-overlap
explanation to fall back on.

**Worked example — the fusion math, literally:**

```python
fused[rc.chunk.id] = score = bm25_weight * bm25_score + vector_weight * vector_score
```

If a chunk scores `0.9` on BM25 and `0.4` on vector: `0.4*0.9 + 0.6*0.4 =
0.36 + 0.24 = 0.60`. A chunk found by *only* vector retrieval at `0.7`
contributes just `0.6*0.7 = 0.42` (no BM25 term to add) — so being found by
both retrievers, even at a lower individual score each, can outrank being
found strongly by just one.

---

## 11. `app/infrastructure/retrieval/lexical_reranker.py` — the real scoring authority

**What it is:** rescales every candidate's score to `0.5 * retrieval_score +
0.5 * query_term_coverage`, and this **overwrites** `RetrievedChunk.score`.

**Why it exists:** read the file's own comment — coverage is *more reliable*
than the upstream score given how weak `HashEmbedder` is, so it gets equal
weight, not a minor adjustment. This is the file that makes the system
trustworthy *despite* using a toy embedder: CRAG's groundedness gate and the
final confidence score both read `RetrievedChunk.score` downstream — and
because this reranker wrote that score last, it is the reranker's judgment,
not the retriever's, that actually decides whether an answer is confident
enough to give.

**What happens without it:** the system would directly trust
`HybridRetriever`'s fused score for the confidence gate — meaning confidence
would be partly driven by the *noisy* vector-similarity component, with no
correction. A nonsense embedding collision (two unrelated chunks landing on
similar hash buckets) could produce artificially high confidence in a wrong
answer, instead of being caught by literal term-coverage disagreement.

**Worked example:** for the leave-policy question, the top chunk shares 4 of
4 meaningful query terms (`annual`, `leave`, `days`, `employees` all appear
literally in the chunk) → `coverage = 1.0`. Combined with whatever the
fused retrieval score was, `blended = 0.5 * retrieval_score + 0.5 * 1.0` —
this is *why* the real captured confidence was `0.703`, comfortably above
both `min_support_score` (0.35) and `min_confidence` (0.35): the coverage
term is doing most of the work to push the score that high, not the
embedding similarity.

---

## 12. `app/application/pipeline.py` — where every gate fires, in order

**What it is:** `QueryPipeline.answer()` — the orchestrator, ~90 lines,
already covered stage-by-stage in
[ARCHITECTURE.md §2](ARCHITECTURE.md#2-the-pipeline-stage-by-stage). This
section focuses on *why each gate exists* and what a real run looks like
through all of them.

**Why three separate "don't answer" gates instead of one:** each one
catches a different failure mode that the others miss:

- **Groundedness gate** (`min_groundedness`, term-overlap on the *raw* top
  chunk) — catches a chunk that scores numerically well but is *topically*
  unrelated (shares structure/stopwords, not real content).
- **Support/abstain gate** (`min_support_score` / `abstain_score`, on the
  *reranked* score) — catches "nothing scored highly enough, even after one
  corrective rewrite attempt."
- **Confidence gate** (`min_confidence`, post-generation) — catches the case
  where retrieval looked fine but the *LLM itself* decided the context
  didn't actually answer the question (returns `INSUFFICIENT_CONTEXT`) or
  where the reranked score, while above the abstain floor, is still below
  the bar configured for *answering* (you can configure `min_confidence`
  higher than `abstain_score` precisely to leave a "low confidence, refuse
  to commit" zone).

**What happens with only one gate (say, just the final confidence check):**
every query would pay the full cost of an LLM call (in this repo's real
captured timing, `llm_ms ≈ 2000ms` for Gemini) even for questions that are
*obviously* unanswerable from the corpus, because nothing would short-circuit
before generation. The groundedness gate exists specifically to fail fast
and cheap (a few regex/set operations) before spending a network round-trip
on a question that retrieval already couldn't ground.

**Worked example — three real outcomes from this exact corpus, captured by
actually running the code:**

```
Q: "How many annual leave days do full-time employees get?"
→ text="Full-time employees accrue 24 days of paid annual leave per calendar year.",
  confidence=0.703, abstained=False

Q: "What is the policy on cryptocurrency trading bonuses?"
→ text="I could not find enough trusted knowledge to answer that.",
  confidence=0.0, abstained=True
  (groundedness gate: zero meaningful overlap between "cryptocurrency
   trading bonuses" and anything in the leave policy — fails before
   generation is even attempted)

Q: "leave"
→ clarification_needed=True,
  clarification_questions=["Could you add more detail? Your question is
  too short to retrieve reliable knowledge — what specifically would you
  like to know?"]
  (ambiguity gate: fewer than 2 meaningful content words — fails before
   retrieval is even attempted, the cheapest possible short-circuit)
```

Three different "no real answer" outcomes, three different gates, each
firing at the cheapest point it could.

**The capped rewrite loop — why `max_rewrites: 1`, not unlimited:**

```python
while support < self._s.crag.min_support_score and rewrites < self._s.crag.max_rewrites:
    rewrites += 1
    query_used = self._rewrite(query_used)
    ...
```

Without the cap, a query that's *fundamentally* unanswerable from the corpus
would loop forever trying rewrite after rewrite, each one still scoring
below threshold — pure wasted latency with no chance of success once the
real problem is "the knowledge just isn't there," not "the phrasing was
off." Capping at 1 means: try exactly one corrective reformulation, then
trust the abstain gate to do its job.

---

## 13. `app/infrastructure/cache/sqlite_cache.py` — skip the expensive path entirely

**What it is:** `SQLiteSemanticCache` — hit requires *both* an exact `scope`
string match *and* cosine similarity ≥ 0.92 against a stored question
embedding within that scope.

**Why two conditions instead of just cosine similarity:** the file's own
comment gives the canonical counter-example — "US→India" vs "India→US" visa
questions are *textually and embedding-wise* extremely similar (same words,
nearly reversed) but have **opposite correct answers**. Cosine similarity
alone would conflate them. `scope` (a sorted, deduplicated list of the
query's first 12 meaningful terms) acts as a coarse pre-filter: two
questions must agree on a near-identical bag of *vocabulary* before cosine
similarity is even consulted, which is a much harder bar for direction-flipped
questions to clear by accident.

**What happens without the cache at all:** every repeated/rephrased question
pays the full pipeline cost again — in this repo's real captured numbers,
that's retrieval (~1ms, cheap) plus an LLM call (~2000ms with Gemini,
*not* cheap) every single time, even for the exact same question asked
twice in the same minute.

**What happens without the scope pre-filter (cosine-only):** beyond the
visa example, picture two questions in this very corpus: "How many leave
days carry over?" and "How many leave days do I get?" — lexically and
embedding-wise close (mostly shared vocabulary, "leave days"), but different
questions with different correct numeric answers (5 vs 24). A cosine-only
cache risks serving the wrong cached number.

**Worked example — TTL and invalidation, the easy parts to forget:**

```python
if now - created > self.ttl:   # default 86400s = 24h
    continue                    # silently skipped, not deleted — lazy expiry
```

Expired rows just sit in the SQLite file unused until you call
`invalidate_all()` (executed automatically by `IngestionService` on any real
content change — see §8) — there's no background sweep job. If you're
debugging "why does `data/semantic_cache.db` keep growing," that's why:
expired rows accumulate until the next full invalidation, by design (simpler
than a TTL-aware delete, and harmless at this scale).

---

## 14. `app/infrastructure/store/file_store.py` — knowledge that's never overwritten

**What it is:** `FileKnowledgeStore` — one JSON file per document
**version**, at `knowledge/docs/<sha1-of-uri>/v<n>.json`, fully loaded into
an in-memory dict at startup.

**Why versions are never overwritten:** the `domain/models.py` file even
defines `KnowledgeUpdateProposal` (status `pending`/`approved`/`rejected`)
hinting at a future approval workflow — the design assumes knowledge
*evolves* and you may need to know what a document said last week, who
changed it, or roll back a bad edit. Overwriting `v1.json` in place would
destroy that history the moment anyone re-ingests a corrected file.

**What happens with in-place overwriting instead:** re-ingest a policy
document with a typo'd number, ingest the corrected version later — with
overwrite, there's no way to tell "was this ever wrong, and for how long,"
which matters a lot for an *enterprise knowledge* tool where someone may
have already acted on the wrong number.

**What happens with the current "load everything into RAM at startup"
design, at scale:** this is the file's own documented limitation — at demo
scale (a handful of markdown files) this is instant and trivial; for a
real enterprise corpus (thousands of SharePoint pages, say) "load the
entire store into a Python dict on every process start" stops being
practical, which is exactly why `IKnowledgeStore` is a port — Postgres is
the named swap target, and nothing above this layer would need to change
when that swap happens.

**Worked example — content-hash-driven versioning, traced from §8:** ingest
`leave_policy.md` → `knowledge/docs/<id>/v1.json` is written. Edit one
sentence, re-ingest → `v2.json` is written *alongside* `v1.json` (not
replacing it); `FileKnowledgeStore._load()` always picks the **latest**
version (`sorted(doc_dir.glob("v*.json"))[-1]`) for active retrieval, but
`v1.json` is still sitting on disk if you ever needed to inspect it.

---

## 15. `app/infrastructure/connectors/` — every source becomes the same shape

### `common.py` — shared plumbing

**Why it exists:** `clean_text`, `stable_id`, `make_doc` are identical
across all 6 connectors (markdown, txt, json, pdf, sharepoint, gitlab_wiki).
Before this existed, each connector had its own copy-pasted version —
factored out specifically *because* a 4th, 5th, 6th connector arrived and the
duplication stopped being "maybe coincidence" and became "clearly the same
logic." (This is the textbook moment to extract a shared module — not
before there were enough real call sites to prove it's actually shared.)

**What happens without `stable_id` being deterministic (e.g. a random
UUID per ingest call instead of `sha1(uri)`):** re-ingesting the exact same
file would create a *new* document ID every time instead of versioning the
existing one — you'd get unbounded duplicate "leave_policy.md" entries in
the store instead of `v1`, `v2`, `v3` of the same document, and retrieval
would return multiple, increasingly stale duplicates of the same content.

### `text_connectors.py` — markdown / txt / json

**Why three nearly-identical classes instead of one generic
"text file" connector:** `can_handle()` differs (`.md`/`.markdown` vs `.txt`
vs `.json`), and `JsonConnector.load()` genuinely does more — it parses
structured records and can emit *multiple* `KnowledgeDocument`s from one
file (one JSON array → N documents, each with its own `title`/`text`
field if present). Collapsing them into one class would mean a string
`if uri.endswith(...)` branch inside `load()` instead of the `can_handle`
dispatch — functionally similar, but it breaks the Open/Closed promise: every
new format would require editing this shared class instead of adding a new
one.

### `pdf_connector.py` — the connector with a real dependency

**Why it imports `pypdf` lazily inside `load()`, not at module top:**
`from pypdf import PdfReader` sits inside the function body. This means the
*module* imports cleanly (and `container.py` can build a `Container` that
includes a `PdfConnector` instance) even in an environment where `pypdf`
isn't installed — the `ImportError` only fires the moment someone actually
tries to ingest a PDF, not at process startup. Small thing, but it means a
missing optional dependency never takes down the whole app.

**What happens with a scanned (image-only) PDF:** `PdfReader.extract_text()`
returns empty/whitespace text per page (no OCR happens), and this connector
explicitly checks for that and raises a clear `ValueError` ("scanned/
image-only PDFs need OCR first") instead of silently ingesting a
zero-content document that would then mysteriously never be retrievable.

### `sharepoint_connector.py` / `gitlab_connector.py` — same shape, real auth

**Why these follow the exact same `urllib`-only pattern as `gemini_llm.py`:**
consistency — once you've read how `GeminiLLM` makes an authenticated HTTPS
call with a bearer token and handles `HTTPError`, you already know how to
read these two files; they're the identical pattern applied to a different
API (GitLab's `PRIVATE-TOKEN` header / Microsoft Graph's OAuth client-
credentials flow instead of Gemini's API-key header).

**What happens if credentials are missing:** both connectors raise a
`ValueError` with the *exact* environment variable and config file path
needed to fix it (`"set tenant_id/client_id in config/providers/
sharepoint.yaml and SHAREPOINT_CLIENT_SECRET in .env"`) — caught by
`routes.py`'s `except ValueError` and surfaced as an HTTP 400 with that
message, so the failure is actionable from the API response alone, not
buried in a stack trace.

---

## 16. `app/infrastructure/llm/` — where text actually gets generated

### `grounded.py` — the contract every provider obeys

**Why the system prompt and prompt-builder are shared, not duplicated per
provider:** anti-hallucination is a property of *what's asked of the model*,
not of *which* model answers. If each provider had its own slightly
different system prompt, "does this system hallucinate" would have a
different answer depending on which provider happens to be active — by
sharing `SYSTEM_PROMPT` and `build_prompt()` verbatim, switching providers
can only change *generation quality*, never *grounding behavior*.

**Worked example — the actual prompt sent to the LLM**, built from the
leave-policy chunk and the real question:

```
CONTEXT:
[1] # Annual Leave Policy

Full-time employees accrue 24 days of paid annual leave per calendar year.
...

QUESTION: How many annual leave days do full-time employees get?

Grounded answer:
```

The `[1]` numbering is what makes citation parsing in `pipeline.py`
(`_parse_citations`, regex `\[(\d+)\]`) possible afterward — the model is
*told* the numbering scheme it must echo back.

### `stub_llm.py` — the LLM that cannot lie

**What it is:** scans the context block line by line, scores each line by
literal term overlap with the question, returns the single best-overlapping
line verbatim with its `[n]` marker.

**Why this matters as a concrete LLM example:** this is the clearest
possible illustration of "grounded generation" because it's *extractive* —
it has no capacity to synthesize, paraphrase, or invent. Compare the two
real outputs captured from this exact repo, same question, same retrieved
context, different provider:

```
StubLLM  (extractive):  "Full-time employees accrue 24 days of paid annual leave per calendar year."
Gemini   (generative):  "Full-time employees accrue 24 days of paid annual leave per calendar year [1]."
```

Nearly identical here because the source sentence already directly answers
the question — but the *mechanism* is fundamentally different: Gemini could
have rephrased, summarized across multiple chunks, or (if context didn't
support it) said `INSUFFICIENT_CONTEXT` in its own words; `StubLLM`
literally cannot do any of those — it can only point at a line that already
existed in the source. That's why `StubLLM` is the offline default: it's a
*structural* hallucination guarantee, not a "the model has been instructed
not to" hallucination guarantee.

**What happens without the heading/markup filter
(`_HEADING`/`_MARKUP_ONLY` regexes):** without them, a question like "what's
the best chatbot model?" could match the markdown heading `### Best For`
purely on word overlap ("best") and return a heading fragment as the
"answer" — clearly wrong, but a real failure mode this connector explicitly
guards against (see the file's own docstring).

### `qwen_llm.py` / `gemini_llm.py` — real generation, same contract

**Why both are ~30-40 lines and look almost identical:** same
`urllib.request` + `json.dumps` + `try/except HTTPError` shape, just
different endpoints and payload field names. Once you've read one, the
other takes 30 seconds — that similarity is intentional, not accidental
convergence: a new provider should be "copy this shape, change the URL and
field names," not "design a new approach."

**What happens when Qwen's Ollama endpoint is unreachable:**
`urllib.request.urlopen` raises (connection refused / timeout); unlike
Gemini's path, `QwenLLM.generate()` does **not** catch it locally — it
propagates up to `Container._build_llm`'s `except Exception`, which is what
actually performs the fallback-to-stub. Worth noting as an asymmetry: the
*decision* to degrade gracefully lives in `container.py` for both providers,
not duplicated inside each provider class.

---

## 17. `app/api/v1/schemas.py` — the boundary between internals and the client

**What it is:** `ChatRequest`, `IngestRequest`, `ApiResponse`, and
`answer_to_dict()`.

**Why `answer_to_dict()` exists as hand-written serialization instead of
just returning `answer.model_dump()`:** the comment in this file says it
outright — chunk **embeddings** are internal representation (a 256-float
list per chunk) that are large, meaningless to a UI, and would leak
implementation details (embedding dimension, the fact that an offline hash
embedder is in use) to any client inspecting the response. `model_dump()`
on the raw `Answer` would include every `Chunk.embedding` nested inside
`retrieved`; this function deliberately reconstructs a lean `sources` list
with only `doc_title`, `doc_uri`, `score`, and a 280-character `snippet`.

**What happens without this boundary:** every API response for a single
chat question would balloon by (256 floats × 4 retrieved chunks × ~20 bytes
per float when JSON-serialized) — tens of KB of numbers no frontend will
ever render, shipped over the wire on every single request, and a client
could reverse-engineer embedding internals it has no business seeing.

**Worked example — the real envelope shape**, captured from this repo's
running server:

```json
{"ok": true, "data": {"text": "...", "confidence": 0.703, "sources": [...]}, "error": null}
```

`ok`/`error` are present on *every* response, success or failure — so a
frontend never needs two different response shapes depending on outcome,
only a different field to check.

---

## 18. `app/api/v1/routes.py` — six endpoints, all thin

**Why every handler is 3-6 lines:** all real logic already lives in
`container.py`/`pipeline.py`/`ingestion.py` — a route handler's only jobs are
(1) call into the container, (2) translate domain exceptions into HTTP status
codes, (3) wrap the result in `ApiResponse`. This is deliberate: business
logic that lived inside a route handler would be untestable without spinning
up FastAPI's `TestClient`; logic that lives in `pipeline.py`/`ingestion.py`
is testable with a plain `Container` and no HTTP layer at all (exactly what
`tests/test_pipeline.py` does).

**What happens without the `except ValueError: raise HTTPException(400,
...)` translation in `/knowledge/ingest`:** an unhandled `ValueError` (e.g.
"no connector handles this URI") would propagate up through FastAPI's
default exception handling and come back as a generic, unhelpful HTTP 500
("Internal Server Error") instead of a 400 with the actual message — the
difference between a client knowing *its request was malformed* versus
thinking *the server is broken*.

---

## 19. `app/main.py` — the only file that knows this is a web app

**What it is:** `create_app()` — logging setup, CORS, router mount.

**Why CORS is hardcoded to `http://localhost:5173`:** that's Vite's default
dev port — the frontend. If you run the frontend on a different port (or
deploy it somewhere else), the browser will block every request with a CORS
error in the console, by design — this is the *one* place that decision
lives, so "why is my frontend's fetch failing silently" always has the same
first thing to check.

**What happens without structured logging setup here:** `log =
logging.getLogger("ekip")` calls elsewhere in the codebase (container.py,
routes.py) would still execute, but without `_setup_logging()`
configuring handlers, Python's logging module would either print nothing
(no handler attached) or fall back to a bare default — `logs/ekip.log`
wouldn't exist at all, and the one debugging signal this app does emit (LLM
fallback warnings, unhandled `/chat` exceptions) would be lost.

---

## 20. `tests/test_pipeline.py` — the one safety net that exists

**Why these specific 4 tests and no others:** they pin the four *routing
outcomes* the entire anti-hallucination design rests on — grounded-with-
citation, cache-hit, clarification, abstention. This is not comprehensive
quality evaluation (see [ARCHITECTURE.md §1](ARCHITECTURE.md#evaluation-is-there-an-eval-model--eval-harness)
for what's genuinely missing there) — it's a **regression** net: if a future
change to `pipeline.py` accidentally makes the system answer
out-of-corpus questions, or stop citing sources, or stop abstaining, one of
these four tests fails immediately.

**What happens without this file:** the four behaviors above all *feel*
correct when you manually try them once during development, but nothing
stops a later refactor of `pipeline.py` (e.g. someone "simplifying" the
groundedness check) from silently breaking abstention — there'd be no
automated signal until a real user got a wrong answer from a query that
should have abstained.

**Worked example — why the fixture writes a *new* file under `tmp_path`
rather than using `knowledge/sources/leave_policy.md` directly:** test
isolation — using the real project's `knowledge/` store would mean tests
mutate (and depend on the state of) the actual development corpus, making
test runs order-dependent and non-repeatable. Building a throwaway
`Container` pointed at `tmp_path` means every test run starts from a clean,
known corpus of exactly one document.

---

## 21. `scripts/seed.py` — the only file that exists purely for convenience

**Why it exists:** ingesting every file in `knowledge/sources/` one curl
command at a time is tedious during local development — this script loops
over the folder and calls the same `Container.ingestion.ingest_uri()` every
real request path uses, just without HTTP in front of it.

**What happens without it:** nothing breaks — this script calls no logic
that doesn't already exist elsewhere; it's pure convenience, which is also
why it's the shortest, least-architected file in the repo (no error
handling beyond what `ingest_uri` already does, no CLI args, no port).

---

## 22. What's deliberately *empty* (and why that's not a bug)

A few things in this codebase look unfinished and aren't oversights:

- **Every `__init__.py`** (`app/__init__.py`, `app/api/__init__.py`, etc.) —
  0 bytes, all of them. Their only job is marking a directory as an
  importable Python package; putting code in them would mean that code runs
  on *any* import from that package, anywhere, which is rarely what you
  want. (`app/domain/` has no `__init__.py` at all — Python 3.3+ implicit
  namespace packages make it importable anyway; the rest of the repo uses
  explicit empty files mostly for IDE/tooling familiarity, not necessity.)
- **`EmbeddingsCfg.provider: Literal["hash", "sentence_transformers"]`** —
  `"sentence_transformers"` is a valid config value Pydantic will accept,
  but `Container._build_embedder` raises `NotImplementedError` if you set
  it. This is the config schema documenting tomorrow's swap point before
  the implementation exists — not a bug, a placeholder with a loud failure
  instead of a silent wrong one.
- **`StoreCfg.provider: Literal["file", "postgres"]`** and
  **`CacheCfg.provider: Literal["sqlite", "redis"]`** — same pattern, same
  reason.
- **`KnowledgeUpdateProposal`** in `domain/models.py` — a fully-defined model
  (`pending`/`approved`/`rejected` status) with **no endpoint, no service,
  nothing else in the codebase that ever constructs one**. It's the
  documented shape of a not-yet-built approval workflow ("propose, version,
  require human approval" — see the README), sketched in the vocabulary
  layer first because that's where this codebase's design process starts
  (per §3: nouns before logic).

---

## 23. Debugging — by symptom

### "I asked a question and got the refusal text / `abstained: true`"

```bash
curl -s -X POST localhost:8000/api/v1/chat -H 'content-type: application/json' \
  -d '{"query":"your question here"}' | python -m json.tool
```

Look at `sources[0].score`. Compare against `crag.min_support_score` (0.35)
and `crag.abstain_score` (0.20) in `config.yaml`. Near-zero → a retrieval/
corpus problem (wrong file ingested, query uses vocabulary not in the
corpus), not a generation problem. Score looks fine but still abstained →
check whether the LLM returned `INSUFFICIENT_CONTEXT`; temporarily set
`llm.provider: stub` to rule out a flaky external model.

### "Cache is returning a stale/wrong answer"

```bash
# stop the backend first — the sqlite file is locked while uvicorn holds it open
rm data/semantic_cache.db   # run from the ekip/ project root
```

Ingestion already calls `invalidate_all()` on any real content change (§8)
— if an edit didn't seem to invalidate the cache, check whether the
re-ingest actually returned a changed document (re-ingesting byte-identical
content is a deliberate no-op).

### "Ingest failed: `No enabled connector handles: <uri>`"

1. Does the URI match a connector's `can_handle()`? (`.md`/`.txt`/`.json`/
   `.pdf` extensions; a GitLab URL needs `/-/wikis/`; a SharePoint URL needs
   `SitePages/...aspx`.)
2. Is that connector actually in `config.yaml` → `connectors.enabled`?
   `GET /api/v1/connectors` shows what's enabled in the running process.

### "I configured Gemini/Qwen but it's silently using the stub"

```bash
curl -s localhost:8000/api/v1/config | python -m json.tool
```

Compare `llm_configured` vs `llm_active` (§6's whole reason for existing).
If they differ, check the uvicorn terminal / `logs/ekip.log` for the
`WARNING` line with the actual underlying error.

### "I want to see where time went in one request"

Every `Answer` carries `timings_ms` (`cache_ms`, `retrieval_ms`, `llm_ms`,
`rewrites`, `total_ms`) — read straight off the API response, no profiler
needed for a first pass.

### "I want to step through the pipeline without HTTP in the way"

```bash
cd backend
EKIP_CONFIG_PATH=../config/config.yaml python -i -c "
from app.container import get_container
c = get_container()
a = c.pipeline().answer('your question here')
print(a.model_dump_json(indent=2))
"
```

You're dropped into a live REPL afterward with `c`/`a` bound — call
`c.pipeline().answer(...)` again with different questions without
restarting. Drop `import pdb; pdb.set_trace()` at the top of
`pipeline.answer()` to step through it line by line.

### "Running the test suite as a sanity check after any change"

```bash
cd backend
python -m pytest tests/ -q
```

`test_pipeline.py` runs in well under a second and tells you immediately if
a change broke one of the four behaviors the whole design rests on.

---

## 24. The shortest possible mental model

> A question goes in. It's checked against a cache (two-part: same rough
> vocabulary *and* similar enough embedding). If it's new, it's matched
> against chunks of your documents by keyword **and** embedding similarity,
> fused and then rescored by literal term overlap. If the best match isn't
> actually relevant — checked twice, before and after generation — the
> system either rephrases and retries once, or gives up and says so. It
> never lets a language model invent an answer from outside those chunks,
> and it tells you, honestly, when it's using a weaker fallback model than
> you asked for.

Every file in `backend/app/` exists to implement one clause of that
paragraph. Frontend and the system-level view live in
[ARCHITECTURE.md](ARCHITECTURE.md).
