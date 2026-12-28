import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import LazyImage from "../LazyImage.jsx";
import Skeleton from "../Skeleton.jsx";
import PageHead from "./PageHead.jsx";
import { Numbers, StatusChip } from "./ui.jsx";
import "./coverage.css";

// Coverage map (FR-006, UC-08). Reads GET /admin/coverage.
//   1. Every handbook, as a map of its chapters: one tile per chapter (step 1).
//   2. A tile gives the pages processed and the figures extracted (the bar compares them inside the
//      handbook); the captions bound are given for the handbook, and on a tile when some are missing (step 2).
//   3. Gaps stand out on the tile: pages but no figure, figures to review (marked by the extractor),
//      figures reported by learners, figures without a caption (step 3).
//   4. A tile opens the figures of its chapter, problem figures first (GET /admin/coverage/{id}/chapters/{ch});
//      each one can be opened in the QA queue (UC-04) (step 4).
//   A1: no handbook loaded -> the page invites the admin to load one (Sources).
export default function Coverage({ page, onSessionExpired }) {
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    api("/admin/coverage", { signal: controller.signal, onSessionExpired })
      .then((data) => setState({ status: "ready", books: data.handbooks }))
      .catch((e) => {
        if (e.name !== "AbortError" && e.status !== 401) setState({ status: "error", error: e.message });
      });
    return () => controller.abort();
  }, [onSessionExpired]);

  const books = state.books;
  return (
    <section className="admin-page dash-page">
      <PageHead page={page} />
      {state.status === "loading" && <Skeleton kind="dashboard" label="Loading the coverage…" />}
      {state.status === "error" && <p className="notice notice-error" role="alert">{state.error}</p>}
      {books?.length === 0 && (
        <div className="admin-empty" role="status">
          <strong>No handbook loaded yet.</strong> <a href="#/admin/sources">Add a handbook on the Sources page</a> to
          see its coverage here.
        </div>
      )}
      {books?.length > 0 && (
        <>
          <Totals books={books} />
          {books.map((h) => <Handbook key={h.id} book={h} onSessionExpired={onSessionExpired} />)}
        </>
      )}
    </section>
  );
}

function Totals({ books }) {
  const sum = (key) => books.reduce((n, b) => n + (b[key] || 0), 0);
  const gaps = books.reduce((n, b) => n + b.chapters.filter(isGap).length, 0);
  const [figures, bound, review, reported] = ["figures", "bound", "needs_review", "reported"].map(sum);
  return (
    <Numbers items={[
      { label: "Pages processed", value: sum("pages"), note: `${books.length} handbook${books.length === 1 ? "" : "s"}` },
      { label: "Figures extracted", value: figures, note: "Ready for the search" },
      { label: "Captions bound", value: percent(bound, figures), note: bound === figures ? "None missing" : `${figures - bound} missing` },
      { label: "Chapters without figures", value: gaps, note: gaps ? "Worth a look" : "No gap" },
      { label: "To review", value: review, note: review ? "Open the QA queue" : "Nothing marked", href: review ? "#/admin/qa" : null },
      { label: "Reported by learners", value: reported, note: reported ? "Open the QA queue" : "No open report", href: reported ? "#/admin/qa" : null },
    ]} />
  );
}

const isGap = (c) => c.chapter !== "" && c.pages > 0 && c.figures === 0;

function Handbook({ book, onSessionExpired }) {
  const [open, setOpen] = useState(null); // the chapter whose figures are shown
  const status = book.searchable ? "searchable" : book.status === "loaded" && !book.licence_known ? "no-licence" : book.status;
  const most = Math.max(1, ...book.chapters.map((c) => c.figures));
  const chapter = book.chapters.find((c) => c.chapter === open);

  return (
    <section className="dash-panel cov-book" aria-label={book.title}>
      <header className="cov-head">
        <div className="cov-name">
          <h2>{book.title}</h2>
          <p className="num">{book.id}</p>
          <StatusChip status={status} />
        </div>
        <div className="cov-meters">
          <Meter label="Pages processed" value={book.pages} of={book.pdf_pages} />
          <Meter label="Captions bound" value={book.bound} of={book.figures} />
          <Meter label="Need no check" value={book.figures - book.needs_review} of={book.figures} />
        </div>
      </header>

      {book.chapters.length === 0 ? (
        <p className="muted">No page of this handbook is in the database yet.</p>
      ) : (
        <ul className="cov-map">
          {book.chapters.map((c) => (
            <li key={c.chapter}>
              <Chapter c={c} most={most} open={open === c.chapter} onToggle={() => setOpen(open === c.chapter ? null : c.chapter)} />
            </li>
          ))}
        </ul>
      )}
      {book.unbound_regions > 0 && (
        <p className="cov-unbound">{book.unbound_regions} more image regions had no caption, so they were not stored as figures.</p>
      )}
      {chapter && <Figures key={open} handbookId={book.id} chapter={chapter} onClose={() => setOpen(null)} onSessionExpired={onSessionExpired} />}
    </section>
  );
}

function Meter({ label, value, of }) {
  const part = of ? Math.min(1, value / of) : 0;
  return (
    <div className="cov-meter">
      <span>{label}</span>
      <b className="num">{value}{of ? <small> of {of}</small> : null}</b>
      <span className="cov-track" aria-hidden="true"><span style={{ width: `${part * 100}%` }} /></span>
    </div>
  );
}

function Chapter({ c, most, open, onToggle }) {
  const missing = c.figures - c.bound;
  const inside = (
    <>
      <span className="cov-tile-name">{c.label}</span>
      <span className="cov-tile-count"><b>{c.figures}</b> figure{c.figures === 1 ? "" : "s"}</span>
      <span className="cov-track" aria-hidden="true">{c.figures > 0 && <span style={{ width: `${(c.figures / most) * 100}%` }} />}</span>
      <span className="cov-tile-pages num">{c.pages} pages</span>
      <span className="cov-flags">
        {isGap(c) && <span className="chip chip-warn">No figures</span>}
        {c.needs_review > 0 && <span className="chip chip-warn">{c.needs_review} to review</span>}
        {c.reported > 0 && <span className="chip chip-failed">{c.reported} reported</span>}
        {missing > 0 && <span className="chip chip-failed">{missing} without caption</span>}
      </span>
    </>
  );
  if (!c.figures) return <div className={`cov-tile cov-tile-empty ${isGap(c) ? "cov-tile-gap" : ""}`}>{inside}</div>;
  return <button type="button" className="cov-tile" aria-expanded={open} onClick={onToggle}>{inside}</button>;
}

const needsCheck = (f) => f.needs_review || f.open_reports > 0 || f.status !== "bound";

function Figures({ handbookId, chapter, onClose, onSessionExpired }) {
  const [state, setState] = useState({ status: "loading" });
  const [only, setOnly] = useState(false); // only the figures that need a check
  const ref = useRef(null);

  useEffect(() => {
    ref.current.scrollIntoView({ block: "nearest", behavior: "smooth" });
    const controller = new AbortController();
    api(`/admin/coverage/${encodeURIComponent(handbookId)}/chapters/${encodeURIComponent(chapter.chapter)}`, {
      signal: controller.signal, onSessionExpired,
    })
      .then((data) => setState({ status: "ready", figures: data.figures }))
      .catch((e) => {
        if (e.name !== "AbortError" && e.status !== 401) setState({ status: "error", error: e.message });
      });
    return () => controller.abort();
  }, [handbookId, chapter.chapter, onSessionExpired]);

  const figures = state.figures || [];
  const problems = figures.filter(needsCheck);
  return (
    <div className="cov-figures" ref={ref}>
      <div className="cov-figures-head">
        <h3>{chapter.label}</h3>
        {problems.length > 0 && (
          <div className="segmented cov-filter" role="group" aria-label="Figures shown">
            <button type="button" aria-pressed={!only} onClick={() => setOnly(false)}>All {figures.length}</button>
            <button type="button" aria-pressed={only} onClick={() => setOnly(true)}>Need a check {problems.length}</button>
          </div>
        )}
        <button type="button" className="btn-text" onClick={onClose}>Close</button>
      </div>
      {state.status === "loading" && <Skeleton rows={2} label="Loading the figures…" />}
      {state.status === "error" && <p className="notice notice-error" role="alert">{state.error}</p>}
      <ul>
        {(only ? problems : figures).map((f) => (
          <li key={f.id} className={`cov-figure ${needsCheck(f) ? "cov-figure-check" : ""}`}>
            <a href={f.image_url} target="_blank" rel="noopener noreferrer" className="cov-thumb" title="Open at full size">
              <LazyImage src={f.thumbnail_url || f.image_url} alt={`Figure ${f.figure_number}`} />
            </a>
            <p className="cov-caption" title={f.caption}>{f.caption}</p>
            <span className="cov-flags">
              {f.needs_review && <span className="chip chip-warn">To review</span>}
              {f.open_reports > 0 && <span className="chip chip-failed">Reported{f.open_reports > 1 ? ` ${f.open_reports} times` : ""}</span>}
              {f.status !== "bound" && <span className="chip chip-failed">No caption</span>}
            </span>
            <p className="cov-figure-foot"><span>Page {f.printed_page}</span><a href={`#/admin/qa/${f.id}`}>{needsCheck(f) ? "Review" : "Check"}</a></p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function percent(part, whole) {
  return whole ? `${Math.floor((part / whole) * 100)}%` : "–";
}
