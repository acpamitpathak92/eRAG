import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type { ChatMessage } from "../types";
import { MessageBubble } from "./MessageBubble";
import {
  CHAT_EMPTY_PROMPT,
  CHAT_EMPTY_HINT,
  CHAT_KEYBOARD_HINT,
  CHAT_PLACEHOLDER,
  CHAT_ERROR_FALLBACK,
  BTN_SEND_LABEL,
} from "../constants";

let counter = 0;
const nextId = () => `m${++counter}-${Date.now()}`;

export function ChatPanel() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [query]);

  const submit = async () => {
    const text = query.trim();
    if (!text || loading) return;
    setMessages((prev) => [...prev, { role: "user", id: nextId(), text }]);
    setQuery("");
    setLoading(true);
    try {
      const answer = await api.chat(text);
      setMessages((prev) => [...prev, { role: "assistant", id: nextId(), answer }]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: "error",
          id: nextId(),
          text: err instanceof ApiError ? err.message : CHAT_ERROR_FALLBACK,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <div className="chat-panel">
      <div className="message-list">
        {messages.length === 0 && (
          <div className="empty-state">
            <p>{CHAT_EMPTY_PROMPT}</p>
            <p className="hint">
              {CHAT_EMPTY_HINT}<br />
              <kbd>Enter</kbd> to send &nbsp;·&nbsp; <kbd>Shift+Enter</kbd> for a new line.
            </p>
          </div>
        )}
        {messages.map((m) => (
          <MessageBubble key={m.id} message={m} />
        ))}
        {loading && (
          <div className="row row-assistant">
            <div className="bubble bubble-assistant typing">
              <span className="dot" />
              <span className="dot" />
              <span className="dot" />
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form className="composer" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <textarea
          ref={textareaRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={CHAT_PLACEHOLDER}
          disabled={loading}
          autoFocus
          rows={1}
        />
        <button type="submit" disabled={loading || !query.trim()}>
          {BTN_SEND_LABEL}
        </button>
      </form>
    </div>
  );
}
