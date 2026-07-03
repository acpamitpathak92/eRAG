import { useState } from "react";
import type { ChatAnswer } from "../api";
import { MarkdownText } from "./MarkdownText";
import {
  INTENT_LABELS,
  BADGE_CACHED,
  BADGE_ABSTAINED,
  CONFIDENCE_SUFFIX,
  UNDERSTOOD_LABEL,
  INTERPRETED_AS,
  CLARIFY_TITLE,
} from "../constants";

function confidenceTone(score: number): string {
  if (score >= 0.7) return "high";
  if (score >= 0.35) return "mid";
  return "low";
}

export function AnswerCard({ answer }: { answer: ChatAnswer }) {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const tone = confidenceTone(answer.confidence);
  const intentLabel = INTENT_LABELS[answer.question_type] ?? answer.question_type;

  return (
    <div className={`answer-card ${answer.abstained ? "abstained" : ""}`}>

      {/* ---- top row: intent + confidence + flags ---- */}
      <div className="answer-badges">
        {answer.question_type && answer.question_type !== "unknown" && (
          <span className={`badge intent intent-${answer.question_type}`}>
            {intentLabel}
          </span>
        )}
        <span className={`badge confidence-${tone}`}>
          {Math.round(answer.confidence * 100)}{CONFIDENCE_SUFFIX}
        </span>
        {answer.cache_hit && <span className="badge cache">{BADGE_CACHED}</span>}
        {answer.abstained && <span className="badge abstain">{BADGE_ABSTAINED}</span>}
      </div>

      {/* ---- correction notice ---- */}
      {answer.corrected_query && (
        <div className="correction-notice">
          <span className="correction-icon">✎</span>
          <span>{INTERPRETED_AS} <em>{answer.corrected_query}</em></span>
        </div>
      )}

      {/* ---- understood as ---- */}
      {answer.key_entities.length > 0 && !answer.abstained && (
        <div className="understood-row">
          <span className="understood-label">{UNDERSTOOD_LABEL}</span>
          {answer.key_entities.map((e) => (
            <span key={e} className="entity-chip">{e}</span>
          ))}
        </div>
      )}

      {/* ---- answer text ---- */}
      <div className="answer-text">
        <MarkdownText text={answer.text} />
      </div>

      {/* ---- clarification ---- */}
      {answer.clarification_needed && answer.clarification_questions.length > 0 && (
        <div className="clarify-box">
          <div className="clarify-title">{CLARIFY_TITLE}</div>
          <ul>
            {answer.clarification_questions.map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ul>
        </div>
      )}

      {/* ---- sources ---- */}
      {answer.sources.length > 0 && (
        <div className="sources-block">
          <button
            className="sources-toggle"
            onClick={() => setSourcesOpen((o) => !o)}
            type="button"
          >
            {sourcesOpen ? "▾" : "▸"} {answer.sources.length} source
            {answer.sources.length > 1 ? "s" : ""}
          </button>
          {sourcesOpen && (
            <ol className="sources-list">
              {answer.sources.map((s, i) => (
                <li key={i}>
                  <div className="source-head">
                    <span className="source-title">{s.doc_title}</span>
                    <span className="source-score">{s.score.toFixed(2)}</span>
                  </div>
                  <div className="source-uri">{s.doc_uri}</div>
                  <p className="source-snippet">{s.snippet}</p>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      {/* ---- timings ---- */}
      <div className="answer-meta">
        {Object.entries(answer.timings_ms).map(([stage, ms]) => (
          <span key={stage} className="timing-chip">
            {stage}: {Math.round(ms)}ms
          </span>
        ))}
      </div>
    </div>
  );
}
