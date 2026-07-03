"""Query understanding: break down what the user is actually asking.

Classifies intent (factual, procedural, comparative, listing, explanatory,
definitional, analytical), extracts key entities, expands the query with
synonyms for better BM25 recall, and detects multi-topic analytical questions
so retrieval can cover each topic independently with enough chunks.

Handles a common real-world pattern:
  "The document discusses X, Y, and Z. Explain the root cause of each..."
where the preamble names the topics and the question asks for structured
analysis — both the topic extraction and the adaptive chunk-count logic
live here so the pipeline gets the right retrieval shape automatically.

Fully deterministic — no model call, no external dependency.
"""
from __future__ import annotations

import re

from app.constants import (
    MAX_TOPIC_WORDS,
    MIN_TOPIC_WORDS,
    MIN_WORD_LEN,
    STOP_WORDS_QU,
    TOKEN_PATTERN,
)
from app.domain.models import QueryAnalysis

_QUESTION_WORDS = {"what", "when", "where", "who", "which", "why", "how"}

# intent patterns — most-specific first, short-circuit on first match
_PATTERNS: list[tuple[re.Pattern, str]] = [
    # structural synthesis — must come first: asks to build a map/graph/order
    # from the knowledge base as a whole, not retrieve a specific fact
    (re.compile(
        r"\b(dependency (graph|map|tree)|relationship map|implementation order|"
        r"create (a |an )?(graph|map|diagram|overview|summary|list) (of|for) (every|all)|"
        r"map (of|out) (all|every)|for every (recommendation|item|issue|component)|"
        r"(all|every) .{0,30} (recommendation|practice|guideline|configuration))\b",
        re.I,
    ), "structural"),
    # multi-topic analytical — must come before explanatory so it wins
    (re.compile(
        r"\b(root cause of each|explain the root cause|for each (issue|topic|case|problem|item)|"
        r"each of (these|the|those)|(analyze|address|discuss|explain) each|"
        r"respective (root cause|mitigation|solution|fix)|"
        r"(experiencing|facing|having|encountering) the following|"
        r"following (issues?|problems?|errors?|challenges?) simultaneously)\b",
        re.I,
    ), "analytical"),
    (re.compile(r"\b(how many|how much|what (number|count|amount|days|hours|percentage|rate|limit|duration))\b", re.I), "factual"),
    (re.compile(r"\b(compare|comparison|difference between|vs\.?|versus|better than|which (is|one) (better|preferred))\b", re.I), "comparative"),
    (re.compile(r"\b(how (do|can|should|to)|what (are the steps|is the process|is the procedure|steps))\b", re.I), "procedural"),
    (re.compile(r"\b(list (all|the|of)|what are (all|the)|give me (all|the list)|enumerate|show (me )?(all )?the)\b", re.I), "listing"),
    (re.compile(r"\b(why|reason for|cause of|explain|understand|what (causes|led to|is the reason))\b", re.I), "explanatory"),
    (re.compile(r"\b(what is|what does|what are|define|definition of|meaning of|describe)\b", re.I), "definitional"),
]

_ANSWER_HINTS: dict[str, str] = {
    "structural": (
        "This question asks you to synthesize and organize information across the "
        "entire knowledge base. Follow these rules strictly:\n"
        "1. ONLY include recommendations, risks, or relationships that are EXPLICITLY "
        "stated in the numbered passages. Cite [n] after every claim.\n"
        "2. If the passages do not explicitly state a relationship (e.g., 'X must come "
        "before Y'), write exactly: 'NOT IN SOURCE — cannot determine from available "
        "knowledge.'\n"
        "3. If a dimension of the question (e.g., prerequisites, affected components) "
        "is not covered in the passages, say so explicitly for that dimension instead "
        "of inventing an answer.\n"
        "4. Never fabricate ordering, dependencies, or risks not present in the source."
    ),
    "analytical":   "",          # built dynamically from extracted topics
    "factual":      "Give the specific number or fact directly. Cite the source with [n].",
    "procedural":   "Explain the process step by step. Number each step clearly.",
    "comparative":  "Compare the options in a structured way, then state a clear conclusion.",
    "listing":      "List every relevant item. Use a structured format.",
    "explanatory":  "Start with the direct reason, then add context if needed.",
    "definitional": "Define it plainly first, then add context or an example if it helps.",
    "unknown":      "Answer directly and concisely. Cite the source with [n].",
}

# verbs that introduce an enumerated topic list in a preamble sentence
_TOPIC_INTRO = re.compile(
    r"\b(discusses?|covers?|addresses?|explains?|mentions?|includes?|describes?|examines?|focuses? on|"
    r"experiencing|facing|having|encountering|dealing with|"
    r"following (issues?|problems?|errors?|challenges?|failures?))\b",
    re.I,
)

# conjunctions that may separate two independent sub-questions (non-topic form)
_COMPOUND_SEP = re.compile(
    r"\b(and also|also|and furthermore|as well as|additionally)\b",
    re.I,
)

# domain-agnostic synonym expansion
_SYNONYMS: dict[str, list[str]] = {
    "leave":          ["vacation", "annual leave"],
    "vacation":       ["leave", "time off"],
    "absence":        ["leave", "time off"],
    "expense":        ["reimbursement", "cost"],
    "reimbursement":  ["expense", "refund"],
    "policy":         ["rule", "guideline"],
    "guideline":      ["policy", "rule"],
    "procedure":      ["process", "steps"],
    "employee":       ["staff", "worker"],
    "staff":          ["employee", "team member"],
    "manager":        ["supervisor", "lead"],
    "approval":       ["sign off", "authorisation"],
    "salary":         ["pay", "compensation"],
    "benefit":        ["perk", "entitlement"],
    "training":       ["learning", "development"],
    "remote":         ["work from home", "wfh"],
    "performance":    ["appraisal", "evaluation"],
    "termination":    ["dismissal", "exit"],
    "onboarding":     ["induction", "orientation"],
    "deployment":     ["release", "rollout"],
    "incident":       ["outage", "issue"],
    "rate limit":     ["429", "quota", "throttle"],
    "429":            ["rate limit", "throttle", "quota"],
    "json":           ["schema", "structured output", "response format"],
    "nondeterministic": ["temperature", "random", "variable output"],
    "deterministic":  ["temperature zero", "consistent output"],
}


class QueryUnderstanding:
    """Analyse a normalised query and return a structured breakdown."""

    def analyze(self, query: str, raw: str = "") -> QueryAnalysis:
        # raw (pre-normalization) lets us detect newline-separated topic lists
        # that _normalize() would otherwise collapse to an unparseable space string
        qtype = self._classify(query)
        topics = (
            self._extract_newline_topics(raw)      # user typed one-per-line
            or self._extract_comma_topics(query)   # comma-separated list
            or self._extract_capital_topics(raw)   # pasted without delimiters, capitalisation is the only boundary
        )

        if qtype == "structural":
            # Structural synthesis: "build a dependency graph of all recommendations"
            # Don't search for graph/dependency/order — search for what's actually
            # in the document (recommendations, best practices, configurations).
            # Use several broad sub-queries so retrieval sweeps the whole corpus.
            sub_queries = [
                "production recommendation best practice",
                "security configuration deployment",
                "api rate limit error handling",
                "implementation configuration settings",
            ]
            entities = self._extract_entities(query)
            hint = _ANSWER_HINTS["structural"]
            extra_chunks = 10    # needs as many chunks as possible

        elif topics:
            # multi-topic analytical: "The document discusses X, Y, Z. Explain..."
            qtype = "analytical"
            sub_queries = topics
            entities = topics
            hint = self._analytical_hint(topics)
            extra_chunks = max(0, len(topics) - 1) * 2

        elif qtype == "comparative":
            # comparative: "Compare X and Y in terms of: A B C"
            subjects, dimensions = self._extract_comparative_info(query)
            sub_queries = subjects if subjects else []
            entities = subjects + self._extract_entities(query)
            hint = self._comparative_hint(subjects, dimensions)
            # estimate how many chunks we need: 1 per dimension (rough proxy)
            dim_count = (
                len(dimensions[0].split()) // 2 + 1  # raw string: words/2 ≈ dimension count
                if len(dimensions) == 1 and " " in dimensions[0]
                else len(dimensions)
            )
            extra_chunks = max(0, dim_count - 2)

        else:
            sub_queries = self._decompose(query)
            entities = self._extract_entities(query)
            hint = _ANSWER_HINTS.get(qtype, _ANSWER_HINTS["unknown"])
            extra_chunks = max(0, len(sub_queries) - 1) * 2

        retrieval_query = self._strip_preamble(query)
        expanded = self._expand(retrieval_query, entities)

        return QueryAnalysis(
            question_type=qtype,
            key_entities=entities,
            expanded_query=expanded,
            sub_queries=sub_queries,
            answer_hint=hint,
            extra_chunks=extra_chunks,
        )

    # ---- topic extraction --------------------------------------------------

    @staticmethod
    def _extract_capital_topics(raw: str) -> list[str]:
        """Detect topics when the user pastes a list WITHOUT commas or newlines,
        e.g. (all on one line, as browsers produce when pasting into <input>):

          '...experiencing the following issues: HTTP 429 errors Invalid JSON Exposed keys'

        Capital letters are the only surviving boundary once newlines are gone.
        Split just before any CamelCase-starting word (Uppercase then lowercase)
        that follows a lowercase character — this skips ALL-CAPS acronyms like
        HTTP, API, JSON that sit INSIDE a phrase, not at the start of a new one.
        """
        if not raw:
            return []
        colon_idx = raw.find(":")
        if colon_idx == -1:
            return []

        after = raw[colon_idx + 1:].strip()
        # Split on: lowercase-or-digit char, whitespace, then Capital+lowercase
        # e.g. "errors Invalid" → split; "HTTP 429" → no split (P is uppercase)
        parts = re.split(r"(?<=[a-z0-9])\s+(?=[A-Z][a-z])", after)
        topics = []
        for part in parts:
            part = part.strip().strip(".,;:")
            words = part.split()
            if MIN_TOPIC_WORDS <= len(words) <= MAX_TOPIC_WORDS:
                topics.append(part.lower())
        return topics if len(topics) >= MIN_TOPIC_WORDS else []

    @staticmethod
    def _extract_comma_topics(query: str) -> list[str]:
        """Find explicitly enumerated topics in a preamble like:
        'The document discusses X, Y, and Z. Explain...'
        Returns the list [X, Y, Z] or [] if no such pattern is found.
        """
        m = _TOPIC_INTRO.search(query)
        if not m:
            return []

        # take everything after the intro verb up to the next sentence boundary
        after_verb = query[m.end():].strip()
        sentence_end = re.search(r"[.!?]", after_verb)
        if sentence_end:
            topic_segment = after_verb[: sentence_end.start()].strip()
        else:
            topic_segment = after_verb.strip()

        # split segment on ", [and] " or " and " — the pattern handles ", and "
        parts = re.split(r",\s+(?:and\s+)?|\s+and\s+", topic_segment, flags=re.I)
        topics: list[str] = []
        for part in parts:
            part = part.strip().strip(".,;:")
            # valid topic: 1–6 words, at least one non-stop word, not a clause
            words = TOKEN_PATTERN.findall(part.lower())
            content_words = [w for w in words if w not in STOP_WORDS_QU and len(w) >= MIN_WORD_LEN]
            if 1 <= len(words) <= 8 and content_words and not re.search(r"\b(explain|describe|identify|recommend)\b", part, re.I):
                topics.append(part.strip())

        return topics if len(topics) >= MIN_TOPIC_WORDS else []

    @staticmethod
    def _extract_newline_topics(raw: str) -> list[str]:
        """Detect topics the user typed one-per-line, e.g.:

            ...experiencing the following issues:
            HTTP 429 rate limit errors
            Malformed JSON responses
            Exposed API keys

        Newlines are the only reliable delimiter here — normalization
        collapses them to spaces before anything else can see them.
        """
        if not raw or "\n" not in raw:
            return []

        # find the colon that introduces the list
        colon_idx = raw.find(":")
        if colon_idx == -1:
            return []

        after = raw[colon_idx + 1:]
        lines = [l.strip() for l in after.splitlines() if l.strip()]
        if len(lines) < 2:
            return []

        topics = []
        for line in lines:
            words = line.split()
            # a valid topic line: 2-10 words, not a standalone sentence (no verb?)
            if MIN_TOPIC_WORDS <= len(words) <= MAX_TOPIC_WORDS:
                topics.append(line.lower())

        return topics if len(topics) >= MIN_TOPIC_WORDS else []

    @staticmethod
    def _strip_preamble(query: str) -> str:
        """Remove the descriptive lead sentence so retrieval focuses on the question.

        'The document discusses X, Y, Z. Explain the root cause...'
                                         ^^^^^^^^^^^^^^^^^^^^^^^^^^
        Returns just the question part, or the full query if no preamble found.
        """
        if not _TOPIC_INTRO.search(query):
            return query
        # find first sentence end followed by a capital / action word
        m = re.search(r"[.!?]\s+([A-Z])", query)
        if m:
            return query[m.start() + 1:].strip()
        return query

    # ---- classification ----------------------------------------------------

    @staticmethod
    def _classify(query: str) -> str:
        for pattern, qtype in _PATTERNS:
            if pattern.search(query):
                return qtype
        return "unknown"

    # ---- entity extraction -------------------------------------------------

    @staticmethod
    def _extract_entities(query: str) -> list[str]:
        words = TOKEN_PATTERN.findall(query.lower())
        entities = [
            w for w in words
            if w not in STOP_WORDS_QU and w not in _QUESTION_WORDS and len(w) >= MIN_WORD_LEN
        ]
        for m in re.finditer(r'"([^"]+)"|\'([^\']+)\'', query):
            phrase = (m.group(1) or m.group(2)).strip().lower()
            if phrase:
                entities.append(phrase)
        seen: set[str] = set()
        result: list[str] = []
        for e in entities:
            if e not in seen:
                seen.add(e)
                result.append(e)
        return result

    # ---- query expansion ---------------------------------------------------

    @staticmethod
    def _expand(query: str, entities: list[str]) -> str:
        extras: list[str] = []
        for entity in entities:
            if entity in _SYNONYMS:
                extras.extend(_SYNONYMS[entity][:2])
        if not extras:
            return query
        return f"{query} {' '.join(extras)}"

    # ---- compound split (non-topic form) -----------------------------------

    @staticmethod
    def _decompose(query: str) -> list[str]:
        """Split 'What is X and also what is Y' into two sub-queries.
        Only fires when both halves have ≥ 2 content words.
        """
        parts = _COMPOUND_SEP.split(query, maxsplit=1)
        candidates = [p.strip() for p in parts if p and not _COMPOUND_SEP.fullmatch(p.strip())]
        if len(candidates) < 2:
            return []
        p1, p2 = candidates[0], candidates[1]

        def _count(s: str) -> int:
            return sum(1 for w in TOKEN_PATTERN.findall(s.lower())
                       if w not in STOP_WORDS_QU and w not in _QUESTION_WORDS and len(w) >= MIN_WORD_LEN)

        return [p1, p2] if _count(p1) >= 2 and _count(p2) >= 2 else []

    # ---- hint builders -----------------------------------------------------

    @staticmethod
    def _extract_comparative_info(query: str) -> tuple[list[str], list[str]]:
        """Extract the two subjects and the dimension list from a comparative question.

        Handles both comma-sep and colon-sep / space-sep dimension lists:
          "Compare X and Y in terms of A, B, C"
          "Compare X and Y in terms of: A B C"
          "Compare X and Y regarding latency, cost"
        Returns (subjects, dimensions) — either list may be empty.
        """
        # --- subjects: "Compare <X> and <Y>" ---
        subject_m = re.search(
            r"\bcompare\s+(.+?)\s+(?:and|vs\.?|versus)\s+(.+?)"
            r"(?:\s+in terms|\s+regarding|\s+on|\s+across|\s+for|\?|:|$)",
            query, re.I,
        )
        subjects: list[str] = []
        if subject_m:
            s1 = subject_m.group(1).strip().strip(".,")
            s2 = subject_m.group(2).strip().strip(".,")
            # keep multi-word subjects but skip if they're too long (caught the wrong group)
            if s1 and len(s1.split()) <= 5:
                subjects.append(s1)
            if s2 and len(s2.split()) <= 5:
                subjects.append(s2)

        # --- dimensions: "in terms of: A B C" or "in terms of A, B, and C" ---
        dim_m = re.search(
            r"(?:in terms of|regarding|on|across|for)\s*:?\s*(.+?)(?:\?|$)",
            query, re.I,
        )
        dimensions: list[str] = []
        if dim_m:
            seg = dim_m.group(1).strip().rstrip(".,?")
            if "," in seg:
                # comma-separated: "latency, cost, reasoning capability, ideal use cases"
                # each comma-delimited part is one dimension (may be multi-word)
                dimensions = [
                    p.strip() for p in re.split(r",\s*(?:and\s+)?", seg)
                    if p.strip()
                ]
            else:
                # colon / space-separated: "latency cost reasoning capability ideal use cases"
                # Don't try to parse compound phrases — pass the whole string to the hint
                # verbatim and let the LLM parse natural groupings. Use individual content
                # words only for the extra_chunks count.
                content_words = [w for w in seg.split() if w not in STOP_WORDS_QU and len(w) >= MIN_WORD_LEN]
                # treat each content word as a dimension proxy for chunk-count purposes
                dimensions = content_words if content_words else seg.split()
                # flag that the raw string should be used in the hint, not the word list
                # (stored as a single-element list so callers can detect this case)
                dimensions = [seg]   # pass raw string; hint will display it naturally

        return subjects, dimensions

    @staticmethod
    def _comparative_hint(subjects: list[str], dimensions: list[str]) -> str:
        """Build a specific hint that names both subjects and every dimension."""
        subject_str = " vs ".join(subjects) if subjects else "the options"
        if not dimensions:
            return (
                f"Compare {subject_str} in a structured way — cover each relevant "
                f"dimension explicitly. Conclude with a clear recommendation. Cite [n]."
            )
        # single raw string (space-sep colon list) — display verbatim
        if len(dimensions) == 1 and " " in dimensions[0]:
            return (
                f"Compare {subject_str}. Cover every dimension mentioned here: "
                f"{dimensions[0]}. "
                f"Use a structured format with a clear section for each dimension. "
                f"End with a recommendation on which to choose and when. Cite [n]."
            )
        # proper list (comma-sep)
        dim_list = ", ".join(f"({i+1}) {d}" for i, d in enumerate(dimensions))
        return (
            f"Compare {subject_str} across these specific dimensions: {dim_list}. "
            f"Use a structured format — one section per dimension. "
            f"End with a recommendation on which to choose and when. Cite [n]."
        )

    @staticmethod
    def _analytical_hint(topics: list[str]) -> str:
        topic_list = ", ".join(f'"{t}"' for t in topics)
        return (
            f"This question asks about {len(topics)} separate topics: {topic_list}. "
            f"For each topic, cover three things: "
            f"(1) root cause or mechanism, "
            f"(2) recommended mitigation or fix, "
            f"(3) relevant configuration settings or architectural patterns. "
            f"Use [n] citations after each key claim."
        )
