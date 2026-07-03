"""The grounded-generation contract shared by every LLM provider.

This is where the spec's "must never hallucinate" becomes an enforceable
property rather than a wish: the system prompt forbids using anything outside
the supplied context, and demands abstention when context is insufficient.
"""

SYSTEM_PROMPT = (
    "You are an enterprise knowledge assistant. Answer ONLY using the numbered "
    "context passages provided. Never use outside knowledge. "
    "Cite every passage you use by its [n] marker.\n\n"
    "When the context does not contain the answer, reply exactly: "
    "INSUFFICIENT_CONTEXT\n\n"
    "When the question asks for structure, relationships, or ordering that the "
    "passages do not explicitly state: do NOT invent it. Instead write exactly "
    "'NOT IN SOURCE' for that dimension, then explain what the passages DO say "
    "about it. Partial answers with clear limitations are better than fabricated "
    "complete answers."
)


def build_prompt(question: str, passages: list[str], answer_hint: str = "") -> str:
    ctx = "\n\n".join(f"[{i + 1}] {p}" for i, p in enumerate(passages))
    hint_line = f"\nResponse format: {answer_hint}" if answer_hint else ""
    return f"CONTEXT:\n{ctx}\n\nQUESTION: {question}{hint_line}\n\nGrounded answer:"
