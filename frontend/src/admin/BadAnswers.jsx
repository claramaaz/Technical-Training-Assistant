import { useEffect, useState } from "react";
import { api } from "../api.js";
import Skeleton from "../Skeleton.jsx";
import { toast } from "../toast.js";

// The answers learners rated bad (FR-010, UC-04), newest first. The Admin reads the question, can open
// the main figure of the answer to correct it, then marks the item handled.
export default function BadAnswers({ onOpenFigure, onSessionExpired }) {
  const [state, setState] = useState({ status: "loading" });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api("/admin/bad-answers", { onSessionExpired })
      .then((data) => setState({ status: "ready", answers: data.answers }))
      .catch((e) => e.status !== 401 && setState({ status: "error", error: e.message }));
  }, [onSessionExpired]);

  async function handled(a) {
    setBusy(true);
    try {
      await api(`/admin/bad-answers/${a.query_id}/${a.user_id}/handled`, { method: "POST", onSessionExpired });
      setState((s) => ({ ...s, answers: s.answers.filter((x) => x !== a) }));
      toast("Marked as handled.", { kind: "good" });
    } catch (e) {
      if (e.status !== 401) toast(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (state.status === "loading") return <Skeleton label="Loading the bad answers…" />;
  if (state.status === "error") return <p className="notice notice-error" role="alert">{state.error}</p>;
  if (state.answers.length === 0) {
    return (
      <div className="dash-panel qa-clear" role="status">
        <strong>No bad answer to review</strong>
        <span>Answers a learner rates "Bad" appear here.</span>
      </div>
    );
  }
  return (
    <ul className="dash-panel qa-bad">
      {state.answers.map((a) => (
        <li key={`${a.query_id}-${a.user_id}`}>
          <span className="qa-item-text">
            <strong>{a.query}</strong>
            <span className="qa-meta">
              Rated bad on {new Date(a.rated_at).toLocaleString()}
              {a.figure ? ` · Figure ${a.figure.number}, page ${a.figure.page}` : " · No figure recorded"}
            </span>
          </span>
          {a.answer ? (
            <details className="qa-bad-answer">
              <summary>Show the answer</summary>
              <p>{a.answer}</p>
            </details>
          ) : (
            <span className="qa-meta qa-bad-answer">Answer not available (the chat was not saved or was deleted).</span>
          )}
          <span className="qa-bad-actions">
            {a.figure && (
              <button type="button" className="btn btn-quiet btn-small" onClick={() => onOpenFigure(a.figure.id)}>
                Correct the figure
              </button>
            )}
            <button type="button" className="btn btn-small" disabled={busy} onClick={() => handled(a)}>Handled</button>
          </span>
        </li>
      ))}
    </ul>
  );
}
