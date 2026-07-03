import { useEffect, useRef, useState } from "react";
import { api, ApiError, auth, type ConfigInfo, type KnowledgeDoc } from "../api";
import { AdminAuthModal } from "./AdminAuthModal";
import { useAdminGate } from "../hooks/useAdminGate";
import {
  SOURCE_LABELS,
  ACCEPTED_FILE_TYPES,
  STATUS_OFFLINE,
  STATUS_CONNECTING,
  ADMIN_SIGNED_IN,
  ADMIN_SIGNOUT_TITLE,
  SECTION_KNOWLEDGE,
  BTN_SYNC_IDLE,
  BTN_SYNC_BUSY,
  SYNC_UP_TO_DATE,
  SYNC_FAILED,
  NO_DOCS_MESSAGE,
  ADD_DOC_LABEL,
  BTN_UPLOAD_LABEL,
  BTN_UPLOAD_SUB,
  URL_PLACEHOLDER,
  BTN_ADD_LABEL,
  BTN_ADDING_LABEL,
  DOC_REFRESH_TITLE,
  DOC_REMOVE_TITLE,
  DOC_REMOVE_CONFIRM,
  GATE_UPLOAD,
  GATE_ADD_URL,
  GATE_SYNC,
  GATE_REFRESH,
  GATE_DELETE,
} from "../constants";

export function Sidebar() {
  const [docs, setDocs]     = useState<KnowledgeDoc[]>([]);
  const [config, setConfig] = useState<ConfigInfo | null>(null);
  const [online, setOnline] = useState<boolean | null>(null);
  const [isAdmin, setIsAdmin] = useState(auth.isLoggedIn());

  const [syncing, setSyncing]     = useState(false);
  const [syncMsg, setSyncMsg]     = useState<string | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);

  const [urlInput, setUrlInput] = useState("");
  const [addMsg, setAddMsg]         = useState<string | null>(null);
  const [addBusy, setAddBusy]       = useState(false);

  const [busyDoc, setBusyDoc] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const { gate, modal, setModal } = useAdminGate();

  const refresh = async () => {
    try {
      const [d, c] = await Promise.all([api.listKnowledge(), api.config()]);
      setDocs(d); setConfig(c); setOnline(true);
    } catch { setOnline(false); }
  };

  useEffect(() => { refresh(); }, []);

  // ── Sync all ───────────────────────────────────────────────────────────────
  const doSyncAll = async () => {
    setSyncing(true); setSyncMsg(null); setSyncError(null);
    try {
      const res = await api.ingestAll();
      if (!res.ingested.length && !res.errors.length) { setSyncMsg(SYNC_UP_TO_DATE); }
      else {
        const ok = res.ingested.length, err = res.errors.length;
        setSyncMsg([ok > 0 ? `${ok} file${ok > 1 ? "s" : ""} synced.` : "", err > 0 ? `${err} failed.` : ""].filter(Boolean).join(" "));
        if (err > 0) setSyncError(res.errors.map(e => `${e.file}: ${e.error}`).join("\n"));
      }
      await refresh();
    } catch (e) { setSyncError(e instanceof ApiError ? e.message : SYNC_FAILED); }
    finally { setSyncing(false); }
  };

  // ── Upload file ────────────────────────────────────────────────────────────
  const doUpload = async (file: File) => {
    setAddBusy(true); setAddMsg(null);
    try {
      const res = await api.uploadFile(file);
      setAddMsg(`Uploaded: ${res.file} (${res.ingested[0]?.chunks ?? 0} chunks)`);
      await refresh();
    } catch (e) { setAddMsg(e instanceof ApiError ? e.message : "Upload failed"); }
    finally { setAddBusy(false); }
  };

  const handleUploadClick = () => {
    gate(GATE_UPLOAD, async () => { fileInputRef.current?.click(); });
  };

  const onFileSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = "";
    doUpload(file);
  };

  // ── Add by URL ─────────────────────────────────────────────────────────────
  const doAddUrl = async () => {
    if (!urlInput.trim()) return;
    setAddBusy(true); setAddMsg(null);
    try {
      const res = await api.ingest(urlInput.trim());
      setAddMsg(`Added: ${res.ingested.map(d => d.title).join(", ")}`);
      setUrlInput("");
      await refresh();
    } catch (e) { setAddMsg(e instanceof ApiError ? e.message : "Failed"); }
    finally { setAddBusy(false); }
  };

  const handleAddUrl = (e: React.FormEvent) => {
    e.preventDefault();
    gate(GATE_ADD_URL, doAddUrl);
  };

  // ── Per-doc actions ────────────────────────────────────────────────────────
  const handleRefresh = (doc: KnowledgeDoc) =>
    gate(GATE_REFRESH, async () => {
      setBusyDoc(doc.id);
      try { await api.reingest(doc.id); await refresh(); }
      catch (e) { alert(e instanceof ApiError ? e.message : "Refresh failed"); }
      finally { setBusyDoc(null); }
    });

  const handleDelete = (doc: KnowledgeDoc) =>
    gate(GATE_DELETE, async () => {
      if (!confirm(DOC_REMOVE_CONFIRM(doc.title))) return;
      setBusyDoc(doc.id);
      try { await api.deleteDoc(doc.id); await refresh(); }
      catch (e) { alert(e instanceof ApiError ? e.message : "Delete failed"); }
      finally { setBusyDoc(null); }
    });

  // ── Logout ─────────────────────────────────────────────────────────────────
  const handleLogout = async () => {
    try { await api.logout(); } catch {}
    auth.clearToken();
    setIsAdmin(false);
  };

  const onAuthSuccess = () => { setIsAdmin(true); modal?.onSuccess(); };

  return (
    <>
      <aside className="sidebar">
        {/* status bar */}
        <div className="sidebar-status">
          <span className={`status-dot ${online === true ? "online" : online === false ? "offline" : "unknown"}`} />
          <span className="status-label">
            {online === false ? STATUS_OFFLINE
              : config ? (config.llm_active.replace("LLM", "").trim() || config.llm_active)
              : STATUS_CONNECTING}
          </span>
          {isAdmin && (
            <button className="btn-logout" onClick={handleLogout} title={ADMIN_SIGNOUT_TITLE}>
              {ADMIN_SIGNED_IN}
            </button>
          )}
        </div>

        <section className="sidebar-section">
          <div className="section-header">
            <h2>{SECTION_KNOWLEDGE}</h2>
            <span className="doc-count">{docs.length}</span>
          </div>

          {/* Sync all */}
          <button className="btn-ingest-all" onClick={() => gate(GATE_SYNC, doSyncAll)}
            disabled={syncing || online === false}>
            {syncing
              ? <><span className="spin">↻</span> {BTN_SYNC_BUSY}</>
              : <><span>↓</span> {BTN_SYNC_IDLE}</>}
          </button>
          {syncMsg   && <p className="sync-msg ok">{syncMsg}</p>}
          {syncError && <p className="sync-msg err">{syncError}</p>}

          {/* Doc list */}
          {docs.length > 0 ? (
            <ul className="doc-list">
              {docs.map(d => (
                <li key={d.id} className={busyDoc === d.id ? "doc-busy" : ""}>
                  <span className="doc-source-badge" title={d.source}>
                    {SOURCE_LABELS[d.source] ?? d.source.slice(0, 4).toUpperCase()}
                  </span>
                  <span className="doc-title" title={d.uri}>{d.title}</span>
                  <span className="doc-chunks">{d.chunks}</span>
                  <div className="doc-actions">
                    <button className="doc-action-btn" title={DOC_REFRESH_TITLE}
                      onClick={() => handleRefresh(d)} disabled={busyDoc === d.id}>↻</button>
                    <button className="doc-action-btn danger" title={DOC_REMOVE_TITLE}
                      onClick={() => handleDelete(d)} disabled={busyDoc === d.id}>×</button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted no-docs">{NO_DOCS_MESSAGE}</p>
          )}

          {/* Add documents */}
          <div className="add-docs-section">
            <p className="add-docs-label">{ADD_DOC_LABEL}</p>

            {/* File upload */}
            <input ref={fileInputRef} type="file" accept={ACCEPTED_FILE_TYPES}
              style={{ display: "none" }} onChange={onFileSelected} />
            <button className="btn-upload" onClick={handleUploadClick} disabled={addBusy}>
              {BTN_UPLOAD_LABEL}
              <span className="btn-upload-sub">{BTN_UPLOAD_SUB}</span>
            </button>

            {/* URL add */}
            <form className="ingest-form" onSubmit={handleAddUrl}>
              <input value={urlInput} onChange={e => setUrlInput(e.target.value)}
                placeholder={URL_PLACEHOLDER} disabled={addBusy} />
              <button type="submit" disabled={addBusy || !urlInput.trim()}>
                {addBusy ? BTN_ADDING_LABEL : BTN_ADD_LABEL}
              </button>
            </form>
            {addMsg && <p className="sync-msg ok">{addMsg}</p>}
          </div>
        </section>
      </aside>

      {/* Admin credential popup */}
      {modal && (
        <AdminAuthModal
          actionLabel={modal.label}
          onSuccess={onAuthSuccess}
          onCancel={() => setModal(null)}
        />
      )}
    </>
  );
}
