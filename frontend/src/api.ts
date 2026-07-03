const BASE_URL = "http://localhost:8000/api/v1";
const TOKEN_KEY = "ekip_admin_token";

// ── token helpers ─────────────────────────────────────────────────────────────
export const auth = {
  getToken: (): string | null => localStorage.getItem(TOKEN_KEY),
  setToken: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clearToken: () => localStorage.removeItem(TOKEN_KEY),
  isLoggedIn: (): boolean => !!localStorage.getItem(TOKEN_KEY),
};

// ── types ─────────────────────────────────────────────────────────────────────

export interface Citation { doc_title: string; doc_uri: string; chunk_id: string; }
export interface Source   { doc_title: string; doc_uri: string; score: number; snippet: string; }

export interface ChatAnswer {
  query_id: string;
  text: string;
  confidence: number;
  cache_hit: boolean;
  abstained: boolean;
  clarification_needed: boolean;
  clarification_questions: string[];
  citations: Citation[];
  sources: Source[];
  question_type: string;
  key_entities: string[];
  corrected_query: string;   // non-empty when the query was auto-corrected
  timings_ms: Record<string, number>;
}

export interface KnowledgeDoc {
  id: string;
  title: string;
  source: string;
  version: number;
  chunks: number;
  uri: string;
}

export interface ConfigInfo {
  llm_configured: string[];
  llm_active: string;
  embeddings: string;
  retrieval: string;
  cache: string;
  connectors: string[];
}

export interface IngestResult  { id: string; title: string; source: string; chunks: number; version: number; }
export interface IngestAllResult { ingested: IngestResult[]; errors: { file: string; error: string }[]; }

interface ApiResponse<T> { ok: boolean; data: T | null; error: string | null; }
export class ApiError extends Error {}
export class AuthError extends Error {}

// ── fetch wrapper ─────────────────────────────────────────────────────────────

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = auth.getToken();
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}`, { headers, ...init });
  } catch {
    throw new ApiError("Could not reach the backend. Is it running?");
  }

  let body: ApiResponse<T> | null = null;
  try { body = await res.json(); } catch { /* non-JSON */ }

  if (res.status === 401) {
    auth.clearToken();
    throw new AuthError((body as any)?.detail ?? "Session expired. Please log in again.");
  }
  if (!res.ok) {
    throw new ApiError((body as any)?.detail ?? body?.error ?? `Request failed (${res.status})`);
  }
  if (!body || body.data === null || body.data === undefined) {
    throw new ApiError(body?.error ?? "Empty response from server");
  }
  return body.data;
}

// ── API surface ───────────────────────────────────────────────────────────────

export const api = {
  // public
  health:        () => request<{ status: string }>("/health"),
  config:        () => request<ConfigInfo>("/config"),
  chat:          (query: string) => request<ChatAnswer>("/chat", { method: "POST", body: JSON.stringify({ query }) }),
  listKnowledge: () => request<KnowledgeDoc[]>("/knowledge"),
  connectors:    () => request<string[]>("/connectors"),

  // auth
  login:  (username: string, password: string) =>
    request<{ token: string }>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),

  // admin — require token
  ingest:    (uri: string) =>
    request<{ ingested: { id: string; title: string; chunks: number }[] }>(
      "/knowledge/ingest", { method: "POST", body: JSON.stringify({ uri }) }),
  ingestAll: () => request<IngestAllResult>("/knowledge/ingest-all", { method: "POST" }),
  reingest:  (docId: string) => request<{ reingested: IngestResult[] }>(`/knowledge/${docId}/reingest`, { method: "POST" }),
  deleteDoc: (docId: string) => request<{ deleted: string; title: string }>(`/knowledge/${docId}`, { method: "DELETE" }),

  uploadFile: async (file: File): Promise<{ file: string; ingested: { id: string; title: string; chunks: number }[] }> => {
    const token = auth.getToken();
    const form  = new FormData();
    form.append("file", file);
    const headers: Record<string, string> = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res  = await fetch(`${BASE_URL}/knowledge/upload`, { method: "POST", headers, body: form });
    const body = await res.json();
    if (res.status === 401) { auth.clearToken(); throw new AuthError(body?.detail ?? "Session expired"); }
    if (!res.ok) throw new ApiError(body?.detail ?? body?.error ?? `Upload failed (${res.status})`);
    return body.data;
  },
};
