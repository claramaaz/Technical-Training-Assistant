import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api.js";
import LazyImage from "../LazyImage.jsx";
import Skeleton from "../Skeleton.jsx";
import { toast } from "../toast.js";
import BadAnswers from "./BadAnswers.jsx";
import PageHead from "./PageHead.jsx";
import { ConfirmModal } from "./ui.jsx";
import "./qa.css";

// QA queue (UC-04; FR-003, BR-003). One item per figure: reported by learners ("Wrong figure", UC-03),
// or marked for a human check by the extractor, or without a bound caption.
//   1. Filter by status (open / resolved / removed), reason and handbook (GET /admin/qa).
//   2. The list is on the left; the chosen item is on the right (on a small screen, one at a time):
//      the figure next to the original handbook page, why it is in the queue, its caption, figure
//      number, pages and paragraph (GET /admin/figures/{id}).
//   3. Act: confirm as correct, correct (caption, figure number, printed page, PDF page, paragraph),
//      remove from answers (kept, can be restored), or leave a note (POST /admin/figures/{id}/review).
//      An item that leaves the list gives way to the next one.
//      "Descriptions": the text an image model wrote about the drawing. The chat uses it only after an
//      admin approved it here, corrected first if needed.
//   4. Every action is in the history with who and when. A correction is re-embedded by the server,
//      so later searches use it.
// #/admin/qa/<figure id> (from the Coverage page) opens that figure, even if it is not in the list.
const STATUS_TABS = [
  { key: "open", label: "Open" },
  { key: "resolved", label: "Resolved" },
  { key: "removed", label: "Removed" },
  { key: "descriptions", label: "Descriptions" },
];
const EMPTY = {
  open: ["All clear", "No open item matches these filters."],
  resolved: ["No resolved item yet", "Items an admin confirmed or corrected appear here."],
  removed: ["No removed figure", "A removed figure stays here and can be restored."],
  descriptions: ["No description to check", "Every description was approved or rejected."],
};
const wide = () => window.matchMedia("(min-width: 960px)").matches; // the same limit as qa.css

export default function QaQueue({ page, arg, onSessionExpired }) {
  const [filters, setFilters] = useState({ status: "open", reason: "all", handbook: "" });
  const [state, setState] = useState({ status: "loading" });
  const [bad, setBad] = useState(false);                 // the "Bad answers" list instead of the figures
  const [selected, setSelected] = useState(arg || null); // figure id open on the right
  const linked = useRef(arg || null);                    // asked for by the address: kept although not in the list
  const request = useRef(0);
  const moved = useRef(false);                           // the admin chose or finished an item: move the focus to it

  const listPlace = useRef(0);                           // small screen: where the list was scrolled to

  // On a small screen the review takes the place of the list: each figure starts at its top, and going
  // back finds the list where it was left.
  useLayoutEffect(() => {
    if (!wide()) window.scrollTo(0, selected ? 0 : listPlace.current);
  }, [selected]);

  // choose(items, current) -> the figure to show once the list has arrived
  const load = useCallback((choose) => {
    const mine = ++request.current;
    const q = new URLSearchParams({ status: filters.status, reason: filters.reason });
    if (filters.handbook) q.set("handbook", filters.handbook);
    return api(`/admin/qa?${q}`, { onSessionExpired })
      .then((data) => {
        if (mine !== request.current) return; // the filters changed in the meantime
        setState({ status: "ready", data });
        setSelected((current) => choose(data.items, current));
      })
      .catch((e) => e.status !== 401 && mine === request.current && setState({ status: "error", error: e.message }));
  }, [filters, onSessionExpired]);

  useEffect(() => {
    setState((s) => ({ ...s, status: s.data ? "refreshing" : "loading" }));
    load((items, current) => {
      if (current && (String(current) === linked.current || items.some((i) => i.id === current))) return current;
      return wide() ? items[0]?.id ?? null : null;
    });
  }, [load]);

  const data = state.data;
  const items = data?.items || [];
  const index = items.findIndex((i) => String(i.id) === String(selected));

  function open(id) {
    linked.current = null;
    if (!selected) listPlace.current = window.scrollY;
    moved.current = true;
    setSelected(id);
  }

  function filter(change) {
    linked.current = null;
    listPlace.current = 0;
    setFilters({ ...filters, ...change });
  }

  function changed(text) {
    toast(text, { kind: "good" });
    if (index < 0) return load((_, current) => current);
    // The items after this one, then those before it: the first that is still listed comes next.
    const order = [...items.slice(index), ...items.slice(0, index).reverse()].map((i) => i.id);
    return load((next) => {
      const following = order.find((id) => next.some((i) => i.id === id)) ?? null;
      moved.current = following !== items[index].id;
      return following;
    });
  }

  return (
    <section className={`admin-page dash-page qa-page ${selected ? "qa-reading" : ""}`}>
      <PageHead page={page}>
        <select className="qa-select" aria-label="Reason" value={filters.reason} onChange={(e) => filter({ reason: e.target.value })}>
          <option value="all">All reasons</option>
          <option value="reported">Reported by learners</option>
          <option value="extraction">From extraction</option>
        </select>
        <select className="qa-select" aria-label="Handbook" value={filters.handbook} onChange={(e) => filter({ handbook: e.target.value })}>
          <option value="">All handbooks</option>
          {data?.handbooks.map((h) => <option key={h.id} value={h.id}>{h.id}</option>)}
        </select>
        <div className="segmented qa-tabs" role="group" aria-label="Status">
          {STATUS_TABS.map((t) => (
            <button key={t.key} type="button" aria-pressed={!bad && filters.status === t.key} onClick={() => { setBad(false); filter({ status: t.key }); }}>
              {t.label}{data && <span className="num"> {data.counts[t.key]}</span>}
            </button>
          ))}
          <button type="button" aria-pressed={bad} onClick={() => setBad(true)}>Bad answers</button>
        </div>
      </PageHead>

      {state.status === "loading" && <Skeleton label="Loading the queue…" />}
      {state.status === "error" && <p className="notice notice-error" role="alert">{state.error}</p>}

      {bad && (
        <BadAnswers onSessionExpired={onSessionExpired}
          onOpenFigure={(id) => { setBad(false); linked.current = String(id); moved.current = true; setSelected(id); }} />
      )}

      {!bad && data && (
        <div className="qa-work">
          <div className={`dash-panel qa-side ${state.status === "refreshing" ? "stale" : ""}`}>
            {items.length === 0 ? (
              <div className="qa-clear" role="status">
                <Checked />
                <strong>{EMPTY[filters.status][0]}</strong>
                <span>{EMPTY[filters.status][1]}</span>
              </div>
            ) : (
              <ul className="qa-list">
                {items.map((it) => (
                  <li key={it.id}><Item it={it} current={String(it.id) === String(selected)} onOpen={() => open(it.id)} /></li>
                ))}
              </ul>
            )}
            {items.length >= 200 && <p className="qa-limit">The first 200 items are listed. Use the filters to see others.</p>}
          </div>

          {selected ? (
            <Review
              key={selected} figureId={selected} focus={moved}
              position={index < 0 ? null : { at: index + 1, of: items.length }}
              onPrevious={index > 0 ? () => open(items[index - 1].id) : null}
              onNext={index >= 0 && index < items.length - 1 ? () => open(items[index + 1].id) : null}
              onBack={() => { linked.current = null; setSelected(null); }}
              onChanged={changed} onSessionExpired={onSessionExpired}
            />
          ) : (
            <div className="dash-panel qa-nothing">
              <p>{items.length ? "Choose a figure in the list to compare it with its handbook page." : "Reported and marked figures are compared with their handbook page here."}</p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function Checked() {
  return (
    <svg width="44" height="44" viewBox="0 0 44 44" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="22" cy="22" r="15" /><path d="M22 2v6M22 36v6M2 22h6M36 22h6M15.500 22.500l4.500 4.500 8.500-9.500" />
    </svg>
  );
}

function Reasons({ it }) {
  return (
    <span className="qa-chips">
      {it.open_reports > 0 && <span className="chip chip-failed">Reported{it.open_reports > 1 ? ` ${it.open_reports} times` : ""}</span>}
      {it.needs_review && <span className="chip chip-warn">Marked by extraction</span>}
      {it.status !== "bound" && <span className="chip chip-failed">No caption</span>}
      {it.hidden && <span className="chip">Removed from answers</span>}
    </span>
  );
}

function Item({ it, current, onOpen }) {
  return (
    <button type="button" className="qa-item" aria-current={current || undefined} onClick={onOpen}>
      <LazyImage className="qa-thumb" src={it.thumbnail_url || it.image_url} alt="" />
      <span className="qa-item-text">
        <span className="qa-item-top"><strong>Figure {it.figure_number}</strong> <span>page {it.printed_page}</span></span>
        <span className="qa-item-caption">{withoutLabel(it)}</span>
        <Reasons it={it} />
      </span>
    </button>
  );
}

// "Figure 5-2. The pitot tube." -> "The pitot tube.": the number is already in bold above it.
function withoutLabel(it) {
  const text = (it.caption || "").replace(/^\s*Fig(?:ure|\.)?\s*[A-Za-z0-9]+-[A-Za-z0-9]+\s*[.:]?\s*/i, "");
  return text || it.caption || "No caption";
}

const ACTION_LABEL = {
  confirmed: "Confirmed as correct", corrected: "Corrected", removed: "Removed from answers",
  restored: "Restored", note: "Note",
  description_approved: "Description approved", description_rejected: "Description rejected",
};
const FIELD_LABEL = {
  caption: "Caption", figure_number: "Figure number", printed_page: "Printed page", pdf_page: "PDF page",
  passage: "Paragraph", description: "Description",
};
const DESCRIPTION_STATUS = { pending: "To check", approved: "Approved", rejected: "Rejected" };

function Review({ figureId, position, focus, onPrevious, onNext, onBack, onChanged, onSessionExpired }) {
  const [fig, setFig] = useState(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState(null); // the correction being written, or null
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [removing, setRemoving] = useState(false);
  const heading = useRef(null);

  useEffect(() => {
    if (focus.current) heading.current?.focus();
    focus.current = false;
    let gone = false;
    api(`/admin/figures/${figureId}`, { onSessionExpired })
      .then((data) => !gone && setFig(data))
      .catch((e) => !gone && e.status !== 401 && setError(e.message));
    return () => { gone = true; };
  }, [figureId, focus, onSessionExpired]);

  function startEdit() {
    setForm({
      caption: fig.caption, figure_number: fig.figure_number, printed_page: fig.printed_page,
      pdf_page: String(fig.pdf_page), passage: fig.paragraphs[0]?.text || "",
    });
  }

  async function act(action, extra, done) {
    setBusy(true);
    setError("");
    try {
      const updated = await api(`/admin/figures/${figureId}/review`, {
        method: "POST", json: { action, note: note.trim() || null, ...extra }, onSessionExpired,
      });
      setFig(updated);
      setNote("");
      setForm(null);
      await onChanged(done);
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

  const name = fig ? `Figure ${fig.figure_number}` : "";
  return (
    <section className="dash-panel qa-review" aria-label="Review">
      <header className="qa-head">
        <button type="button" className="btn btn-quiet btn-small qa-back" onClick={onBack}>← List</button>
        <div className="qa-head-text">
          <h2 ref={heading} tabIndex={-1}>{fig ? name : error ? "Not available" : "Loading…"}</h2>
          {fig && <p>{fig.handbook}, page {fig.printed_page}</p>}
        </div>
        {position && (
          <div className="qa-steps">
            <span className="num">{position.at} of {position.of}</span>
            <button type="button" className="qa-step" onClick={onPrevious} disabled={!onPrevious || busy} aria-label="Previous figure">‹</button>
            <button type="button" className="qa-step" onClick={onNext} disabled={!onNext || busy} aria-label="Next figure">›</button>
          </div>
        )}
      </header>

      <div className="qa-body">
        {error && <p className="notice notice-error qa-all" role="alert">{error}</p>}
        {!fig && !error && <div className="qa-all"><Skeleton kind="answer" label="Loading the figure…" /></div>}
        {fig && (
          <>
            <Sheet title="Shown to learners" src={fig.image_url} alt={fig.caption} />
            <Sheet title={`Handbook page (PDF page ${fig.pdf_page})`} src={fig.page_image_url} alt={`PDF page ${fig.pdf_page}`}
              link={fig.source_pdf_url && <a href={fig.source_pdf_url} target="_blank" rel="noopener noreferrer">FAA PDF</a>} />
            <div className="qa-info">
              {form ? (
                <CorrectForm form={form} setForm={setForm} onSubmit={saveCorrection} />
              ) : (
                <>
                  <Why fig={fig} />
                  <dl className="qa-data">
                    <dt>Caption</dt><dd>{fig.caption}</dd>
                    <dt>Paragraph that refers to it</dt>
                    <dd>
                      {fig.paragraphs[0] ? <Paragraph text={fig.paragraphs[0].text} /> : <em>No paragraph refers to this figure.</em>}
                      {fig.paragraphs.length > 1 && <span className="qa-meta"> And {fig.paragraphs.length - 1} more.</span>}
                    </dd>
                  </dl>
                </>
              )}
              {fig.description && !fig.hidden && !form && (
                <Description key={`${fig.description.status} ${fig.description.text}`} item={fig.description} busy={busy}
                  onApprove={(description) => act("approve_description", { description }, `Description of ${name} approved. The chat can use it.`)}
                  onReject={() => act("reject_description", {}, `Description of ${name} rejected.`)} />
              )}
              <div className="qa-note">
                <label className="field">Note
                  <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000}
                    placeholder="Optional: what you checked, or why you cannot decide yet" />
                </label>
                {note.trim() && !form && !fig.hidden && (
                  <button type="button" className="btn-text" disabled={busy} onClick={() => act("note", {}, "Note saved. The figure stays in its list.")}>
                    Save the note and decide later
                  </button>
                )}
              </div>
              <History entries={fig.history} />
            </div>
          </>
        )}
      </div>

      {fig && (
        <footer className="qa-foot">
          {/* Each button has its own key: without it React reuses the "Correct" button element as
              "Save correction" (same place) and the browser treats the same click as a submit. */}
          {form ? (
            <>
              <button key="save" type="submit" form="qa-correct" className="btn" disabled={busy}>{busy ? "Saving…" : "Save correction"}</button>
              <button key="cancel" type="button" className="btn btn-quiet" onClick={() => setForm(null)} disabled={busy}>Cancel</button>
            </>
          ) : fig.hidden ? (
            <button key="restore" type="button" className="btn" disabled={busy}
              onClick={() => act("restore", {}, `${name} restored: it can appear in answers again.`)}>
              Restore to answers
            </button>
          ) : (
            <>
              <button key="confirm" type="button" className="btn" disabled={busy}
                onClick={() => act("confirm", {}, `${name} confirmed as correct.`)}>
                It is correct
              </button>
              <button key="correct" type="button" className="btn btn-quiet" disabled={busy} onClick={startEdit}>Correct it</button>
              <button key="remove" type="button" className="btn btn-quiet qa-danger" disabled={busy} onClick={() => setRemoving(true)}>
                Remove<span className="qa-foot-long"> from answers</span>
              </button>
              <span className="qa-foot-note">The learner who reported it no longer sees it; others do until you correct or remove it.</span>
            </>
          )}
        </footer>
      )}
      {removing && (
        <ConfirmModal title={`Remove ${name} from all answers?`} action="Remove" danger onClose={() => setRemoving(false)}
          onConfirm={() => act("remove", {}, `${name} removed from answers. Restore it from the Removed list.`)}>
          Learners stop seeing it. It is kept, and you can restore it from the Removed list.
        </ConfirmModal>
      )}
    </section>
  );
}

function Sheet({ title, src, alt, link }) {
  return (
    <figure className="qa-sheet">
      <figcaption>{title}{link}</figcaption>
      <a href={src} target="_blank" rel="noopener noreferrer" title="Open at full size">
        <LazyImage key={src} src={src} alt={alt} />
      </a>
    </figure>
  );
}

function Why({ fig }) {
  if (fig.hidden) return <div className="qa-why"><h3>Removed from answers</h3><p>No learner sees this figure.</p></div>;
  if (!fig.reports.length && !fig.needs_review && fig.status === "bound") return null;
  return (
    <div className="qa-why">
      <h3>Why it is here</h3>
      {fig.reports.map((r) => (
        <p key={r.id}>
          <strong>{r.reason || "Reported without a reason"}</strong>
          <span>Asked: “{r.query}”</span>
          <span className="qa-meta">{r.reported_by}, {formatTime(r.flagged_at)}</span>
        </p>
      ))}
      {fig.needs_review && <p>The extraction was not sure of this crop or caption. Check that both match the page.</p>}
      {fig.status !== "bound" && <p>No caption was found for this figure.</p>}
    </div>
  );
}

function Description({ item, busy, onApprove, onReject }) {
  const [text, setText] = useState(item.text);
  return (
    <div className="qa-description">
      <h3>What the drawing shows <span className={`chip ${item.status === "pending" ? "chip-warn" : ""}`}>{DESCRIPTION_STATUS[item.status]}</span></h3>
      <label className="field">Description by {item.model}
        <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} maxLength={6000} />
      </label>
      <p className="qa-meta">Compare every count, colour and number with the drawing. The chat uses this text only once it is approved.</p>
      <div className="qa-description-actions">
        <button type="button" className="btn btn-small" disabled={busy || !text.trim()} onClick={() => onApprove(text)}>Approve description</button>
        <button type="button" className="btn btn-quiet btn-small" disabled={busy || item.status === "rejected"} onClick={onReject}>Reject</button>
      </div>
    </div>
  );
}

function Paragraph({ text }) {
  const [all, setAll] = useState(false);
  if (text.length < 260) return text;
  return (
    <>
      {all ? text : `${text.slice(0, 220).trimEnd()}…`}{" "}
      <button type="button" className="btn-text qa-more" onClick={() => setAll(!all)}>{all ? "Less" : "Read all"}</button>
    </>
  );
}

function CorrectForm({ form, setForm, onSubmit }) {
  const set = (name) => (e) => setForm({ ...form, [name]: e.target.value });
  return (
    <form className="qa-form" onSubmit={onSubmit} id="qa-correct">
      <label className="field qa-form-wide">Caption
        <textarea rows={3} value={form.caption} onChange={set("caption")} maxLength={1000} required autoFocus />
      </label>
      <label className="field">Figure number
        <input value={form.figure_number} onChange={set("figure_number")} pattern="[A-Za-z0-9]{1,4}-[A-Za-z0-9]{1,5}" required />
      </label>
      <label className="field">Printed page
        <input value={form.printed_page} onChange={set("printed_page")} maxLength={20} required />
      </label>
      <label className="field">PDF page
        <input type="number" min={1} value={form.pdf_page} onChange={set("pdf_page")} required />
      </label>
      <p className="field-hint qa-form-wide">Learners are shown the printed page. The PDF page chooses the page image.</p>
      <label className="field qa-form-wide">Paragraph that refers to the figure
        <textarea rows={5} value={form.passage} onChange={set("passage")} maxLength={5000} />
      </label>
    </form>
  );
}

function History({ entries }) {
  if (!entries.length) return null;
  return (
    <details className="qa-history">
      <summary>History ({entries.length})</summary>
      <ol>
        {entries.map((h, i) => (
          <li key={i}>
            <strong>{ACTION_LABEL[h.action]}</strong>
            <span className="qa-meta">{h.by || "a deleted account"}, {formatTime(h.at)}</span>
            {h.changes && Object.entries(h.changes).map(([k, [from, to]]) => (
              <span key={k}>{FIELD_LABEL[k] || k}: “{String(from)}” → “{String(to)}”</span>
            ))}
            {h.note && <span>Note: {h.note}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}

function formatTime(value) {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
