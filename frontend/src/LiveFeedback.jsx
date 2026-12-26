import { useEffect } from "react";
import { usePending } from "./api.js";
import { dismissToast, toast, useToasts } from "./toast.js";

// Feedback shared by every screen: the loading line at the top, the messages in the corner, and
// a warning while the device is offline.
export default function LiveFeedback() {
  const pending = usePending();
  const toasts = useToasts();

  useEffect(() => {
    const offline = () => toast("You are offline. Questions cannot be sent until the connection is back.", { id: "network", kind: "error", duration: 0 });
    const online = () => toast("You are back online.", { id: "network", kind: "good", duration: 4000 });
    if (!navigator.onLine) offline();
    window.addEventListener("offline", offline);
    window.addEventListener("online", online);
    return () => {
      window.removeEventListener("offline", offline);
      window.removeEventListener("online", online);
    };
  }, []);

  return (
    <>
      {pending && <div className="top-progress" aria-hidden="true" />}
      <div className="toasts" role="status">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            <span>{t.text}</span>
            {t.action && (
              <button type="button" className="btn-text" onClick={() => { dismissToast(t.id); t.action.onClick(); }}>
                {t.action.label}
              </button>
            )}
            <button type="button" className="toast-close" onClick={() => dismissToast(t.id)} aria-label="Dismiss">×</button>
          </div>
        ))}
      </div>
    </>
  );
}
