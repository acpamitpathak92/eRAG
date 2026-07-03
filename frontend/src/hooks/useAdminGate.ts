import { useRef, useState } from "react";
import { auth } from "../api";

/**
 * Gate any async action behind admin credentials.
 *
 * Usage:
 *   const { gate, modal, setModal } = useAdminGate();
 *
 *   // in a click handler:
 *   gate("Delete document", async () => {
 *     await api.deleteDoc(id);
 *     await refresh();
 *   });
 *
 *   // in JSX:
 *   {modal && <AdminAuthModal actionLabel={modal.label}
 *     onSuccess={modal.onSuccess} onCancel={() => setModal(null)} />}
 */

export interface PendingModal {
  label:     string;
  onSuccess: () => void;
}

export function useAdminGate() {
  const [modal, setModal] = useState<PendingModal | null>(null);
  const pendingAction = useRef<(() => Promise<void>) | null>(null);

  const gate = (label: string, action: () => Promise<void>) => {
    if (auth.isLoggedIn()) {
      action().catch(console.error);
      return;
    }
    pendingAction.current = action;
    setModal({
      label,
      onSuccess: () => {
        setModal(null);
        const fn = pendingAction.current;
        pendingAction.current = null;
        fn?.().catch(console.error);
      },
    });
  };

  return { gate, modal, setModal };
}
