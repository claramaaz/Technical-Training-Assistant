import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import "../chat/chat.css"; // the review window uses the styles of the View source window
import LazyImage from "../LazyImage.jsx";
import Skeleton from "../Skeleton.jsx";
import PageHead from "./PageHead.jsx";

// QA queue (UC-04; FR-003, BR-003). One item per figure: reported by learners ("Wrong figure", UC-03),
// or marked for a human check by the extractor, or without a bound caption.
//   1. Filter by status (open / resolved / removed), reason and handbook (GET /admin/qa).
//   2. Open an item: the figure next to the original handbook page, its caption, figure number, pages,
//      paragraph, and the questions that triggered the reports (GET /admin/figures/{id}).
//   3. Act: confirm as correct, correct (caption, figure number, printed page, PDF page, paragraph),
//      remove from answers (kept, can be restored), or leave a note (POST /admin/figures/{id}/review).
//      "Descriptions to check": the text an image model wrote about the drawing. The chat uses it only
//      after an admin approved it here, corrected first if needed.
//   4. Every action is in the history with who and when. A correction is re-embedded by the server,
//      so later searches use it.
const STATUS_TABS = [
  { key: "open", label: "Open" },
  { key: "resolved", label: "Resolved" },
  { key: "removed", label: "Removed" },
  { key: "descriptions", label: "Descriptions to check" },
];

export default function QaQueue({ page, onSessionExpired }) {
  const [filters, setFilters] = useState({ status: "open", reason: "all", handbook: "" });
  const [state, setState] = useState({ status: "loading" });
  const [selected, setSelected] = useState(null); // figure id open in the review window
  const [message, setMessage] = useState(null);

  const load = useCallback(() => {
    const q = new URLSearchParams({ status: filters.status, reason: filters.reason });
    if (filters.handbook) q.set("handbook", filters.handbook);
    return api(`/admin/qa?${q}`, { onSessionExpired })
      .then((data) => setState({ status: "ready", data }))
      .catch((e) => e.status !== 401 && setState({ status: "error", error: e.message }));
  }, [filters, onSessionExpired]);

  useEffect(() => {
    setState((s) => ({ ...s, status: s.data ? "refreshing" : "loading" }));
    load();
  }, [load]);

  const data = state.data;
  const items = data?.items || [];
  return (
    <section className="admin-page">
      <PageHead page={page} />

      <div className="qa-filters">
        <div className="segmented" role="group" aria-label="Status">
          {STATUS_TABS.map((t) => (
            <button key={t.key} type="button" aria-pressed={filters.status === t.key}
              onClick={() => setFilters({ ...filters, status: t.key })}>
              {t.label}{data ? ` (${data.counts[t.key]})` : ""}
            </button>
          ))}
        </div>
        <label className="field qa-select">
          Reason
          <select value={filters.reason} onChange={(e) => setFilters({ ...filters, reason: e.target.value })}>
            <option value="all">All reasons</option>
            <option value="reported">Reported by learners</option>
            <option value="extraction">From extraction</option>
          </select>
        </label>
        <label className="field qa-select">
          Handbook
          <select value={filters.handbook} onChange={(e) => setFilters({ ...filters, handbook: e.target.value })}>
            <option value="">All handbooks</option>
            {data?.handbooks.map((h) => <option key={h.id} value={h.id}>{h.id}</option>)}
          </select>
        </label>
      </div>

      {message && <p className="notice notice-info" role="status">{message}</p>}
      {state.status === "loading" && <Skeleton label="Loading the queue…" />}
      {state.status === "error" && <p className="notice notice-error" role="alert">{state.error}</p>}
      {data && items.length === 0 && (
        <div className="admin-empty" role="status">
          {filters.status === "open" ? (
            <><strong>Nothing to review.</strong> No open item matches these filters (UC-04 A3).</>
          ) : filters.status === "resolved" ? (
            <><strong>No resolved item yet.</strong> Items an admin confirmed or corrected appear here.</>
          ) : filters.status === "descriptions" ? (
            <><strong>No description to check.</strong> Every description was approved or rejected.</>
          ) : (
            <><strong>No removed figure.</strong> A removed figure stays here and can be restored.</>
          )}
        </div>
      )}
      {items.length > 0 && (
        <ul className={`qa-list stagger ${state.status === "refreshing" ? "stale" : ""}`}>
          {items.map((it) => (
            <li key={it.id}>
              <button type="button" className="qa-item" onClick={() => setSelected(it.id)}>
                <LazyImage className="qa-thumb" src={it.thumbnail_url || it.image_url} alt="" />
                <span className="qa-body">
                  <span className="qa-source">
                    <span className="fig-tag">Figure {it.figure_number}</span> {it.handbook}, page {it.printed_page}
                  </span>
                  <span className="qa-caption">{it.caption}</span>
                  <span className="qa-chips">
                    {it.open_reports > 0 && (
                      <span className="chip chip-failed">Reported {it.open_reports > 1 ? `${it.open_reports} times` : "once"}</span>
                    )}
                    {it.needs_review && <span className="chip chip-queued">To review (extraction)</span>}
                    {it.status !== "bound" && <span className="chip chip-failed">No caption</span>}
                    {it.hidden && <span className="chip">Removed</span>}
                  </span>
                  {it.last_action && (
                    <span className="qa-meta">
                      Last: {ACTION_LABEL[it.last_action.action]} by {it.last_action.by || "a deleted account"},{" "}
                      {formatTime(it.last_action.at)}
                    </span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {items.length >= 200 && <p className="muted">Only the first 200 items are listed; use the filters.</p>}

      <p className="qa-note qa-help">
        A report only puts a figure in this queue: the figure keeps appearing in answers until you correct or
        remove it.
      </p>
      <p className="admin-req">Requirements: {page.requirement}</p>

      {selected && (
        <ReviewDialog
          figureId={selected}
          onClose={() => setSelected(null)}
          onChanged={(text) => {
            setMessage(text);
            load();
          }}
          onSessionExpired={onSessionExpired}
        />
      )}
    </section>
  );
}

const ACTION_LABEL = {
  confirmed: "confirmed as correct", corrected: "corrected", removed: "removed from answers",
  restored: "restored", note: "note", description_approved: "description approved",
  description_rejected: "description rejected",
};
const DESCRIPTION_STATUS = { pending: "To check", approved: "Approved", rejected: "Rejected" };
const FIELD_LABEL = {
  caption: "Caption", figure_number: "Figure number", printed_page: "Printed page", pdf_page: "PDF page",
  passage: "Paragraph", description: "Description",
};

function ReviewDialog({ figureId, onClose, onChanged, onSessionExpired }) {
  const ref = useRef(null);
  const [fig, setFig] = useState(null);
  const [error, setError] = useState("");
  const [mode, setMode] = useState("view"); // view | edit
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [form, setForm] = useState(null);
  const [description, setDescription] = useState("");

  useEffect(() => {
    ref.current?.showModal();
    api(`/admin/figures/${figureId}`, { onSessionExpired })
      .then((data) => {
        setFig(data);
        setDescription(data.description?.text || "");
      })
      .catch((e) => e.status !== 401 && setError(e.message));
  }, [figureId, onSessionExpired]);

  function startEdit() {
    setForm({
      caption: fig.caption, figure_number: fig.figure_number, printed_page: fig.printed_page,
      pdf_page: String(fig.pdf_page), passage: fig.paragraphs[0]?.text || "",
    });
    setMode("edit");
  }

  async function act(action, extra = {}, done) {
    setBusy(true);
    setError("");
    try {
      const updated = await api(`/admin/figures/${figureId}/review`, {
        method: "POST", json: { action, note: note.trim() || null, ...extra }, onSessionExpired,
      });
      setFig(updated);
      setDescription(updated.description?.text || "");
      setNote("");
      setMode("view");
      onChanged(done);
    } catch (e) {
      if (e.status !== 401) setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function saveCorrection(event) {
    event.preventDefault();
    const pdf = Number.parseInt(form.pdf_page, 10);
    act("correct", { ...form, pdf_page: Number.isNaN(pdf) ? null : pdf },
      `Figure ${form.figure_number} corrected. Later searches use the correction.`);
  }

  const set = (name) => (e) => setForm({ ...form, [name]: e.target.value });

  return (
    <dialog ref={ref} className="source-dialog qa-dialog" aria-labelledby="qa-title" onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}>
      <div className="source-inner">
        <header className="source-head">
          <div>
            <h2 id="qa-title">
              {fig ? <>Review Figure {fig.figure_number}</> : "Loading…"}
              {fig?.hidden && <span className="chip qa-removed-chip">Removed from answers</span>}
            </h2>
            {fig && <p className="plate-source">{fig.handbook}, page {fig.printed_page} (PDF page {fig.pdf_page})</p>}
          </div>
          <button type="button" className="source-close" onClick={onClose} aria-label="Close">×</button>
        </header>

        <div className="source-body qa-body-grid">
          {error && <p className="notice notice-error qa-span" role="alert">{error}</p>}
          {!fig && !error && <div className="qa-span"><Skeleton kind="answer" label="Loading the figure…" /></div>}
          {fig && (
            <>
              <section className="source-col">
                <h3>Stored figure</h3>
                <a href={fig.image_url} target="_blank" rel="noopener noreferrer" className="source-img-link">
                  <LazyImage src={fig.image_url} alt={fig.caption} />
                </a>
              </section>
              <section className="source-col">
                <h3>Original handbook page</h3>
                <a href={fig.page_image_url} target="_blank" rel="noopener noreferrer" className="source-img-link">
                  <LazyImage key={fig.page_image_url} src={fig.page_image_url} alt={`PDF page ${fig.pdf_page}`} />
                </a>
                {fig.source_pdf_url && (
                  <p className="source-note">
                    <a href={fig.source_pdf_url} target="_blank" rel="noopener noreferrer">Open the FAA PDF at page {fig.pdf_page}</a>
                  </p>
                )}
              </section>

              <section className="qa-span qa-panel">
                {mode === "view" ? (
                  <dl className="qa-data">
                    <dt>Caption</dt><dd>{fig.caption}</dd>
                    <dt>Figure number</dt><dd>{fig.figure_number} (chapter {fig.figure_number.split("-")[0]})</dd>
                    <dt>Printed page</dt><dd>{fig.printed_page}</dd>
                    <dt>PDF page</dt><dd>{fig.pdf_page}</dd>
                    <dt>Paragraph</dt>
                    <dd>{fig.paragraphs[0]?.text || <em>No paragraph refers to this figure.</em>}
                      {fig.paragraphs.length > 1 && <span className="muted"> ({fig.paragraphs.length - 1} more paragraph{fig.paragraphs.length > 2 ? "s" : ""} also refer to it)</span>}
                    </dd>
                  </dl>
                ) : (
                  <form className="qa-form" onSubmit={saveCorrection} id="qa-correct">
                    <label className="field qa-wide">Caption
                      <textarea rows={2} value={form.caption} onChange={set("caption")} maxLength={1000} required />
                    </label>
                    <label className="field">Figure number
                      <input value={form.figure_number} onChange={set("figure_number")} pattern="[A-Za-z0-9]{1,4}-[A-Za-z0-9]{1,5}" required />
                      <span className="field-hint">The tag; the chapter follows it</span>
                    </label>
                    <label className="field">Printed page
                      <input value={form.printed_page} onChange={set("printed_page")} maxLength={20} required />
                      <span className="field-hint">The page cited to learners</span>
                    </label>
                    <label className="field">PDF page
                      <input type="number" min={1} value={form.pdf_page} onChange={set("pdf_page")} required />
                      <span className="field-hint">Gives the page image and the PDF link</span>
                    </label>
                    <label className="field qa-wide">Paragraph that refers to the figure
                      <textarea rows={4} value={form.passage} onChange={set("passage")} maxLength={5000} />
                    </label>
                  </form>
                )}
              </section>

              {fig.description && !fig.hidden && (
                <section className="qa-span qa-panel">
                  <h3>What the figure shows{" "}
                    <span className={`chip ${fig.description.status === "pending" ? "chip-queued" : ""}`}>
                      {DESCRIPTION_STATUS[fig.description.status]}
                    </span>
                  </h3>
                  <label className="field">
                    Written by {fig.description.model} from the drawing. Compare every count, colour and number with
                    the figure, and correct the text if needed. The chat uses it only once approved.
                    <textarea rows={7} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={6000} />
                  </label>
                  <p className="qa-description-actions">
                    <button type="button" className="btn" disabled={busy || !description.trim()}
                      onClick={() => act("approve_description", { description },
                        `Description of Figure ${fig.figure_number} approved: the chat can use it.`)}>
                      Approve description
                    </button>{" "}
                    <button type="button" className="btn btn-quiet" disabled={busy || fig.description.status === "rejected"}
                      onClick={() => act("reject_description", {}, `Description of Figure ${fig.figure_number} rejected.`)}>
                      Reject description
                    </button>
                  </p>
                </section>
              )}

              {fig.reports.length > 0 && (
                <section className="qa-span qa-panel">
                  <h3>Open reports</h3>
                  <ul className="qa-reports">
                    {fig.reports.map((r) => (
                      <li key={r.id}>
                        <span className="qa-label">Question:</span> {r.query}
                        <br /><span className="qa-label">Reason:</span> {r.reason || <em>no reason given</em>}
                        <br /><span className="qa-meta">{r.reported_by}, {formatTime(r.flagged_at)}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <section className="qa-span qa-panel">
                <label className="field">Note (optional; required to save a note alone)
                  <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000}
                    placeholder="What you checked, or why you cannot decide yet" />
                </label>
              </section>

              {fig.history.length > 0 && (
                <section className="qa-span qa-panel">
                  <h3>History</h3>
                  <ol className="qa-history">
                    {fig.history.map((h, i) => (
                      <li key={i}>
                        <strong>{ACTION_LABEL[h.action]}</strong> by {h.by || "a deleted account"}, {formatTime(h.at)}
                        {h.changes && (
                          <ul>
                            {Object.entries(h.changes).map(([k, [from, to]]) => (
                              <li key={k}>{FIELD_LABEL[k] || k}: “{String(from)}” → “{String(to)}”</li>
                            ))}
                          </ul>
                        )}
                        {h.note && <div className="qa-meta">Note: {h.note}</div>}
                      </li>
                    ))}
                  </ol>
                </section>
              )}
            </>
          )}
        </div>

        {fig && (
          <footer className="source-foot qa-actions-bar">
            {/* Each button has its own key: without it React reuses the "Correct…" button element as
                "Save correction" (same place) and the browser treats the same click as a submit. */}
            {mode === "edit" ? (
              <>
                <button key="cancel" type="button" className="btn btn-quiet" onClick={() => setMode("view")} disabled={busy}>Cancel</button>
                <button key="save" type="submit" form="qa-correct" className="btn" disabled={busy}>{busy ? "Saving…" : "Save correction"}</button>
              </>
            ) : fig.hidden ? (
              <button key="restore" type="button" className="btn" disabled={busy}
                onClick={() => act("restore", {}, `Figure ${fig.figure_number} restored: it can appear in answers again.`)}>
                Restore to answers
              </button>
            ) : (
              <>
                <button key="confirm" type="button" className="btn" disabled={busy}
                  onClick={() => act("confirm", {}, `Figure ${fig.figure_number} confirmed as correct.`)}>
                  Confirm as correct
                </button>
                <button key="correct" type="button" className="btn btn-quiet" disabled={busy} onClick={startEdit}>Correct…</button>
                <button key="note" type="button" className="btn btn-quiet" disabled={busy || !note.trim()}
                  onClick={() => act("note", {}, "Note saved; the item stays open.")}>
                  Save note only
                </button>
                <button key="remove" type="button" className="btn btn-quiet qa-danger" disabled={busy}
                  onClick={() => window.confirm(`Remove Figure ${fig.figure_number} from all answers? It is kept and can be restored.`)
                    && act("remove", {}, `Figure ${fig.figure_number} removed from answers. Restore it from the Removed tab.`)}>
                  Remove from answers
                </button>
              </>
            )}
          </footer>
        )}
      </div>
    </dialog>
  );
}

function formatTime(value) {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
