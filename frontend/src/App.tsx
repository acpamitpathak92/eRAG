import { useState } from "react";
import { ChatPanel } from "./components/ChatPanel";
import { HelpModal } from "./components/HelpModal";
import { Sidebar } from "./components/Sidebar";
import { APP_TITLE, APP_SUBTITLE, HELP_BUTTON_LABEL, HELP_BUTTON_TOOLTIP } from "./constants";

function App() {
  const [helpOpen, setHelpOpen] = useState(false);

  return (
    <>
      <div className="app-shell">
        <header className="app-header">
          <h1>{APP_TITLE}</h1>
          <span className="subtitle">{APP_SUBTITLE}</span>
          <button className="btn-help" onClick={() => setHelpOpen(true)} title={HELP_BUTTON_TOOLTIP}>
            {HELP_BUTTON_LABEL}
          </button>
        </header>
        <div className="app-body">
          <Sidebar />
          <main className="main">
            <ChatPanel />
          </main>
        </div>
      </div>

      {helpOpen && <HelpModal onClose={() => setHelpOpen(false)} />}
    </>
  );
}

export default App;
