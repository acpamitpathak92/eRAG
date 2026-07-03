import { useEffect, useRef, useState } from "react";
import { api, ApiError, auth } from "../api";
import {
  AUTH_MODAL_TITLE,
  AUTH_MODAL_SUB,
  AUTH_USERNAME_PLACEHOLDER,
  AUTH_PASSWORD_PLACEHOLDER,
  AUTH_ERROR_FALLBACK,
  BTN_CANCEL,
  BTN_VERIFYING,
  BTN_CONTINUE,
} from "../constants";

interface Props {
  actionLabel: string;
  onSuccess:   () => void;
  onCancel:    () => void;
}

export function AdminAuthModal({ actionLabel, onSuccess, onCancel }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading]   = useState(false);
  const [error, setError]       = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => { inputRef.current?.focus(); }, []);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape") onCancel(); };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [onCancel]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true); setError(null);
    try {
      const res = await api.login(username.trim(), password);
      auth.setToken(res.token);
      onSuccess();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : AUTH_ERROR_FALLBACK);
      setPassword("");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="modal-card" onClick={e => e.stopPropagation()}>
        <h2 className="modal-title">{AUTH_MODAL_TITLE}</h2>
        <p className="modal-sub">
          {AUTH_MODAL_SUB(actionLabel)}
        </p>
        <form className="modal-form" onSubmit={handleSubmit}>
          <input ref={inputRef} type="text" placeholder={AUTH_USERNAME_PLACEHOLDER}
            value={username} onChange={e => setUsername(e.target.value)} disabled={loading} />
          <input type="password" placeholder={AUTH_PASSWORD_PLACEHOLDER}
            value={password} onChange={e => setPassword(e.target.value)} disabled={loading} />
          {error && <p className="modal-error">{error}</p>}
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onCancel}>{BTN_CANCEL}</button>
            <button type="submit" disabled={loading || !username || !password}>
              {loading ? BTN_VERIFYING : BTN_CONTINUE}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
