import { useEffect } from "react";
import { HELP_TITLE, HELP_SECTIONS } from "../constants";

export function HelpModal({ onClose }: { onClose: () => void }) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [onClose]);

  const { what, knowledge, asking, answer, admin } = HELP_SECTIONS;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="help-modal" onClick={e => e.stopPropagation()}>
        <div className="help-header">
          <h2>{HELP_TITLE}</h2>
          <button className="help-close" onClick={onClose}>×</button>
        </div>

        <div className="help-body">

          <section className="help-section">
            <h3>{what.heading}</h3>
            <p><strong>{what.body}</strong></p>
          </section>

          <section className="help-section">
            <h3>{knowledge.heading}</h3>
            {knowledge.items.map((item, i) => (
              <div className="help-item" key={i}>
                <span className="help-label">{item.label}</span>
                <p>{item.text}</p>
              </div>
            ))}
          </section>

          <section className="help-section">
            <h3>{asking.heading}</h3>
            {asking.items.map((item, i) => (
              <div className="help-item" key={i}>
                <span className="help-label">{item.label}</span>
                <p>{item.text}</p>
              </div>
            ))}
          </section>

          <section className="help-section">
            <h3>{answer.heading}</h3>
            {answer.items.map((item, i) => (
              <div className="help-item" key={i}>
                <span className="help-label">{item.label}</span>
                <p>{item.text}</p>
                {"bullets" in item && item.bullets && (
                  <ul className="help-list">
                    {item.bullets.map((b, j) => (
                      <li key={j}><strong>{b.range}</strong> — {b.desc}</li>
                    ))}
                  </ul>
                )}
                {"footer" in item && item.footer && <p>{item.footer}</p>}
              </div>
            ))}
          </section>

          <section className="help-section">
            <h3>{admin.heading}</h3>
            <p>{admin.body}</p>
            <p>{admin.footer}</p>
          </section>

        </div>
      </div>
    </div>
  );
}
