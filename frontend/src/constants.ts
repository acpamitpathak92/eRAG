// ── App ───────────────────────────────────────────────────────────────────────
export const APP_TITLE    = "EKIP";
export const APP_SUBTITLE = "Enterprise Knowledge Intelligence Platform";

// ── Header ────────────────────────────────────────────────────────────────────
export const HELP_BUTTON_LABEL   = "? Help";
export const HELP_BUTTON_TOOLTIP = "How does this work?";

// ── Sidebar — status bar ──────────────────────────────────────────────────────
export const STATUS_OFFLINE      = "Backend offline";
export const STATUS_CONNECTING   = "Connecting…";
export const ADMIN_SIGNED_IN     = "Admin ✓  Sign out";
export const ADMIN_SIGNOUT_TITLE = "Sign out of admin";

// ── Sidebar — knowledge section ───────────────────────────────────────────────
export const SECTION_KNOWLEDGE   = "Knowledge base";

export const BTN_SYNC_IDLE    = "↓ Sync all sources";
export const BTN_SYNC_BUSY    = "↻ Syncing…";

export const SYNC_UP_TO_DATE  = "Already up to date.";
export const SYNC_FAILED      = "Sync failed";

export const NO_DOCS_MESSAGE  =
  "No documents yet. Click Sync all sources or upload a file below.";

export const ADD_DOC_LABEL    = "Add a document";
export const BTN_UPLOAD_LABEL = "📁 Upload a file";
export const BTN_UPLOAD_SUB   = ".pdf  .md  .txt  .json";
export const URL_PLACEHOLDER  = "Paste a URL…";
export const BTN_ADD_LABEL    = "Add";
export const BTN_ADDING_LABEL = "…";

export const DOC_REFRESH_TITLE = "Refresh from source";
export const DOC_REMOVE_TITLE  = "Remove from knowledge base";
export const DOC_REMOVE_CONFIRM = (title: string) =>
  `Remove "${title}" from the knowledge base?`;

export const GATE_UPLOAD  = "upload a document";
export const GATE_ADD_URL = "add a URL";
export const GATE_SYNC    = "sync all sources";
export const GATE_REFRESH = "refresh this document";
export const GATE_DELETE  = "delete this document";

export const ACCEPTED_FILE_TYPES = ".md,.txt,.json,.pdf";

export const SOURCE_LABELS: Record<string, string> = {
  markdown:    "MD",
  txt:         "TXT",
  json:        "JSON",
  pdf:         "PDF",
  sharepoint:  "SP",
  gitlab_wiki: "GL",
  url:         "WEB",
};

// ── Chat panel ────────────────────────────────────────────────────────────────
export const CHAT_EMPTY_PROMPT = "Ask a question about the ingested knowledge.";
export const CHAT_EMPTY_HINT   =
  "Tip: paste multi-line queries to ask about several issues at once.";
export const CHAT_KEYBOARD_HINT =
  "Enter to send · Shift+Enter for a new line.";
export const CHAT_PLACEHOLDER  = "Ask a question… (Shift+Enter for new line)";
export const BTN_SEND_LABEL    = "Send";
export const CHAT_ERROR_FALLBACK = "Something went wrong";

// ── Answer card ───────────────────────────────────────────────────────────────
export const INTENT_LABELS: Record<string, string> = {
  factual:      "Fact",
  procedural:   "How-to",
  comparative:  "Compare",
  listing:      "List",
  explanatory:  "Why",
  definitional: "Definition",
  analytical:   "Analysis",
  structural:   "Structure",
  unknown:      "General",
};

export const BADGE_CACHED    = "cached";
export const BADGE_ABSTAINED = "abstained";
export const CONFIDENCE_SUFFIX   = "% confident";
export const UNDERSTOOD_LABEL    = "understood:";
export const INTERPRETED_AS      = "Interpreted as:";
export const CLARIFY_TITLE       = "Could you clarify?";

// ── Admin auth modal ──────────────────────────────────────────────────────────
export const AUTH_MODAL_TITLE       = "Admin credentials required";
export const AUTH_MODAL_SUB         = (action: string) =>
  `To ${action}, please sign in as admin.`;
export const AUTH_USERNAME_PLACEHOLDER = "Username";
export const AUTH_PASSWORD_PLACEHOLDER = "Password";
export const AUTH_ERROR_FALLBACK    = "Invalid credentials";
export const BTN_CANCEL             = "Cancel";
export const BTN_VERIFYING          = "Verifying…";
export const BTN_CONTINUE           = "Continue";

// ── Help modal ────────────────────────────────────────────────────────────────
export const HELP_TITLE = "How EKIP works";

export const HELP_SECTIONS = {
  what: {
    heading: "🧠 What is this?",
    body: `EKIP is your personal knowledge assistant. You feed it your documents — PDFs, Word files, web pages, internal wikis — and then simply ask it questions in plain English. It reads through everything and gives you a precise, sourced answer. No scrolling through documents yourself.`,
  },
  knowledge: {
    heading: "📚 The knowledge base (left panel)",
    items: [
      {
        label: "Knowledge base · number",
        text: "The number shows how many documents the system currently knows about. Think of it as the size of your library.",
      },
      {
        label: "Sync all sources",
        text: "Loads every document from the server's knowledge/sources/ folder into the system. If you've added new files there, click this to make them available. Already-loaded files are safely skipped — nothing gets duplicated.",
      },
      {
        label: "MD · PDF · TXT · JSON · WEB badges",
        text: "The coloured tag beside each document name shows its file type — Markdown, PDF, plain text, JSON data, or a web page. It's just a quick label so you can see where the information came from.",
      },
      {
        label: "The number at the end of each document (e.g. 5)",
        text: "This is the chunk count — how many pieces the document was split into. Long documents are broken into smaller sections so the system can pinpoint the exact paragraph that answers your question, rather than reading the whole thing every time.",
      },
      {
        label: "↻ Refresh button",
        text: "Re-reads the document from its original location and updates it. Useful if you've changed a file or want the latest version of a web page.",
      },
      {
        label: "× Remove button",
        text: "Removes the document from the knowledge base. The original file is not deleted — just this system's copy of it.",
      },
    ],
  },
  asking: {
    heading: "💬 Asking questions",
    items: [
      {
        label: "Type and press Enter",
        text: "Type your question naturally — the way you'd ask a colleague. Press Enter to send. Use Shift + Enter to add a new line if your question is long or covers multiple topics.",
      },
      {
        label: "Multi-topic questions",
        text: "You can ask about several things at once by putting each topic on its own line. The system will handle each one separately and combine the answers.",
      },
    ],
  },
  answer: {
    heading: "📊 Understanding the answer",
    items: [
      {
        label: "Fact · How-to · Compare · List · Why · Definition",
        text: "The coloured tag at the top of each answer shows what type of question the system detected. It uses this to format the answer appropriately — for example, a \"How-to\" question gets a numbered step list, while a \"Compare\" question gets a side-by-side breakdown.",
      },
      {
        label: "Confidence (e.g. 70% confident)",
        text: "This tells you how closely the answer matches your question. It's calculated by measuring how much the retrieved document sections overlap with what you asked.",
        bullets: [
          { range: "70 – 100%", desc: "Strong match. The document clearly covers your question." },
          { range: "35 – 70%",  desc: "Reasonable match. The answer is likely correct but the source may only partially cover it." },
          { range: "Below 35%", desc: "The system will refuse to answer rather than guess." },
        ],
      },
      {
        label: "Understood: [terms]",
        text: "The keywords the system extracted from your question. If these don't look right, try rephrasing — clearer keywords lead to better answers.",
      },
      {
        label: "Cached (badge)",
        text: "You (or someone else) asked a very similar question recently. The system reused the stored answer instead of searching again — making the response almost instant.",
      },
      {
        label: "Sources (e.g. \"2 sources\")",
        text: "Click to expand the exact document sections the answer was pulled from. Each one shows:",
        bullets: [
          { range: "Document name", desc: "which file it came from" },
          { range: "Score",         desc: "how relevant that section was (0 = unrelated, 1 = perfect match)" },
          { range: "Snippet",       desc: "the actual text passage used" },
        ],
        footer: "The system never makes up information — if it can't find a good match it says so instead of guessing.",
      },
      {
        label: "I could not find enough trusted knowledge…",
        text: "This means none of your documents contained a reliable answer to the question. The system chose not to guess. Try adding more relevant documents to the knowledge base, or rephrase your question.",
      },
      {
        label: "Timings (e.g. llm: 2004ms)",
        text: "Small technical numbers at the bottom showing how long each step took. cache = checking stored answers, retrieval = searching documents, llm = generating the response.",
      },
    ],
  },
  admin: {
    heading: "🔒 Admin features",
    body: "Uploading, refreshing, or removing documents requires admin credentials. A login popup will appear automatically when you try any of these actions. Once signed in, you stay signed in for 24 hours — no repeated logins.",
    footer: "Credentials are set by whoever manages this server.",
  },
};
