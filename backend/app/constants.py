"""Shared constants for the EKIP backend.

Single source of truth for every magic value that was previously scattered
across 6+ files. Import from here — never redefine locally.
"""
from __future__ import annotations

import re

# ── text tokenisation ─────────────────────────────────────────────────────────

TOKEN_PATTERN     = re.compile(r"[a-z0-9]+")
WHITESPACE_PATTERN = re.compile(r"\s+")
CITATION_PATTERN  = re.compile(r"\[(\d+)\]")
HTML_TAG_PATTERN  = re.compile(r"<[^>]+>")

# ── word-level gates ──────────────────────────────────────────────────────────

MIN_WORD_LEN      = 3   # tokens shorter than this are noise; ignored in scoring
MIN_CONTENT_WORDS = 2   # a query with fewer content words triggers clarification
MIN_LINE_WORDS    = 3   # StubLLM ignores lines with fewer meaningful words
MIN_TOPIC_WORDS   = 2   # minimum words for a phrase to count as a topic
MAX_TOPIC_WORDS   = 12  # maximum words per extracted topic phrase

# ── pipeline ──────────────────────────────────────────────────────────────────

MAX_SCOPE_TERMS   = 12  # content words kept when building the semantic-cache scope key

# ── output formatting ─────────────────────────────────────────────────────────

SNIPPET_MAX_CHARS    = 280   # characters kept for source snippets in API responses
ERROR_DETAIL_MAX_CHARS = 300 # bytes read from an HTTP error response body

# ── retrieval ─────────────────────────────────────────────────────────────────

BM25_FLOOR_SCORE        = 0.5   # minimum score for the single best small-corpus hit
HYBRID_POOL_MULTIPLIER  = 2     # retriever candidate pool = top_k × this before fusion
RERANK_SCORE_WEIGHT     = 0.5   # LexicalReranker: weight on upstream retrieval score
RERANK_COVERAGE_WEIGHT  = 0.5   # LexicalReranker: weight on query-term coverage

# ── LLM / generation ─────────────────────────────────────────────────────────

INSUFFICIENT_CONTEXT = "INSUFFICIENT_CONTEXT"  # sentinel returned by every LLM provider

# ── networking ────────────────────────────────────────────────────────────────

GROQ_USER_AGENT          = "ekip/1.0"
MS_OAUTH_BASE_URL        = "https://login.microsoftonline.com"
SHAREPOINT_GRAPH_BASE    = "https://graph.microsoft.com/v1.0"
SHAREPOINT_GRAPH_SCOPE   = "https://graph.microsoft.com/.default"

# ── stop-word sets ────────────────────────────────────────────────────────────
# Three distinct sets because each context needs different coverage:
#   STOP_WORDS_RERANK   — small; keeps coverage scoring sensitive to domain terms
#   STOP_WORDS_PIPELINE — comprehensive; used for groundedness/scope/ambiguity
#   STOP_WORDS_QU       — domain-aware; strips analytical scaffolding for entity extraction

STOP_WORDS_RERANK: frozenset[str] = frozenset({
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is",
    "are", "what", "which", "who", "how", "when", "do", "does", "did",
    "can", "get", "many", "with",
})

STOP_WORDS_PIPELINE: frozenset[str] = frozenset({
    # articles / prepositions / conjunctions
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are",
    "was", "were", "be", "been", "being", "at", "by", "from", "as",
    # question words
    "what", "which", "who", "how", "when", "where", "why", "do", "does", "did",
    "can", "could", "would", "should", "will", "shall",
    # pronouns / determiners
    "i", "me", "my", "we", "you", "it", "its", "they", "them", "their",
    "this", "that", "these", "those",
    # filler
    "with", "about", "tell", "give", "please", "get", "let", "need",
    "also", "just", "have", "has", "had",
    # structural meta-words — appear in questions, not in knowledge-base answers
    "explain", "describe", "define", "identify", "discuss", "document", "discusses",
    "root", "cause", "causes", "each", "issue", "issues", "topic", "topics",
    "recommend", "appropriate", "mitigation", "mitigations", "prevent", "prevention",
    "architectural", "configuration", "pattern", "patterns", "setting", "settings",
    "practice", "practices", "measure", "measures", "respective", "relevant",
    "following", "covers", "addresses", "mentions",
})

STOP_WORDS_QU: frozenset[str] = frozenset({
    # articles / prepositions
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "are",
    "was", "were", "be", "been", "being",
    # question words
    "what", "which", "who", "how", "when", "where", "why", "do", "does", "did",
    "can", "could", "would", "should", "will", "shall",
    # pronouns
    "i", "me", "my", "we", "you", "it", "its", "they", "them", "their",
    "this", "that", "these", "those",
    # filler
    "with", "about", "tell", "give", "please", "get", "let", "need",
    "list", "show", "find", "help", "also", "just", "have", "has",
    # quantifiers
    "many", "much", "all", "any", "some", "few", "more", "less", "most",
    # analytical scaffolding — not domain topics
    "explain", "explanation", "describes", "describe", "define", "definition",
    "compare", "comparison", "enumerate",
    "steps", "step", "process", "procedure", "way", "ways", "difference",
    "between", "versus", "reason", "cause", "causes", "use", "used", "using",
    "number", "count", "amount", "rate", "percentage", "duration", "limit",
    "root", "each", "issue", "issues", "topic", "topics", "problem", "problems",
    "recommend", "recommendation", "appropriate", "mitigation", "identify",
    "prevent", "architectural", "configuration", "pattern", "patterns",
    "setting", "settings", "practice", "practices", "measure", "measures",
    "document", "discusses", "discuss", "covers", "cover", "addresses",
    "mentions", "following", "respective", "relevant",
})
