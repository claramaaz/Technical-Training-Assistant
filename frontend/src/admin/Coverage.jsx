import { Fragment, useEffect, useState } from "react";
import { api } from "../api.js";
import LazyImage from "../LazyImage.jsx";
import Skeleton from "../Skeleton.jsx";
import PageHead from "./PageHead.jsx";

// Coverage map (FR-006, UC-08). Reads GET /admin/coverage.
//   1. Every handbook with its chapters (step 1).
//   2. Per chapter: pages processed, figures extracted, captions bound, figures to review (marked by the
//      extractor) and figures reported by learners (step 2).
//   3. Gaps stand out: a chapter with pages but no figure, figures to review, reported figures (step 3).
//   4. A chapter opens on its figures, problem figures first (GET /admin/coverage/{id}/chapters/{ch});
//      reported figures lead to the QA queue (UC-04) (step 4).
//   A1: no handbook loaded -> the page invites the admin to load one (Sources).
export default function Coverage({ page, onSessionExpired }) {
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    api("/admin/coverage", { signal: controller.signal, onSessionExpired })
      .then((data) => setState({ status: "ready", data }))
      .catch((e) => {
        if (e.name !== "AbortError" && e.status !== 401) setState({ status: "error", error: e.message });
      });
    return () => controller.abort();
  }, [onSessionExpired]);

  return (
    <section className="admin-page">
      <PageHead page={page} />
      {state.status === "loading" && <Skeleton rows={3} label="Loading the coverage…" />}
      {state.status === "error" && <p className="notice notice-error" role="alert">{state.error}</p>}
      {state.status === "ready" && state.data.handbooks.length === 0 && (
        <div className="admin-empty" role="status">
          <strong>No handbook loaded yet.</strong> <a href="#/admin/sources">Add a handbook on the Sources page</a> to
          see its coverage here.
        </div>
      )}
      {state.status === "ready" &&
        state.data.handbooks.map((h) => <Handbook key={h.id} book={h} onSessionExpired={onSessionExpired} />)}
      <p className="admin-req">Requirements: {page.requirement}</p>
    </section>
  );
}

function Handbook({ book, onSessionExpired }) {
  const [open, setOpen] = useState(null); // the chapter whose figures are shown
  const bound = book.figures ? Math.round((book.bound / book.figures) * 100) : null;
  const status = book.searchable ? "searchable" : book.status === "loaded" && !book.licence_known ? "no-licence" : book.status;

  return (
    <section className="panel cov-book">
      <div className="cov-head">
        <div>
          <h2>{book.title}</h2>
          <p className="doc-id">{book.id}</p>
        </div>
        <span className={`chip chip-${status === "no-licence" ? "failed" : status}`}>
          {{ searchable: "Searchable", loading: "Loading", failed: "Failed", loaded: "Loaded", "no-licence": "Licence missing" }[status] || status}
        </span>
      </div>

      <dl className="cov-totals">
        <div><dt>Pages processed</dt><dd className="num">{book.pages}{book.pdf_pages ? ` of ${book.pdf_pages}` : ""}</dd></div>
        <div><dt>Figures extracted</dt><dd className="num">{book.figures}</dd></div>
        <div><dt>Captions bound</dt><dd className="num">{book.bound}{bound !== null ? ` (${bound}%)` : ""}</dd></div>
        <div><dt>To review</dt><dd className="num">{book.needs_review}</dd></div>
        <div><dt>Reported by learners</dt><dd className="num">{book.reported}</dd></div>
        {book.unbound_regions !== null && book.unbound_regions !== undefined && (
          <div><dt>Regions without caption</dt><dd className="num">{book.unbound_regions}</dd></div>
        )}
      </dl>

      {book.chapters.length === 0 ? (
        <p className="muted">No page of this handbook is in the database yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="table cov-table">
            <thead>
              <tr>
                <th>Chapter</th>
                <th className="num">Pages</th>
                <th className="num">Figures</th>
                <th className="num">Captions bound</th>
                <th className="num">To review</th>
                <th className="num">Reported</th>
              </tr>
            </thead>
            <tbody>
              {book.chapters.map((c) => {
                const gap = c.chapter !== "" && c.pages > 0 && c.figures === 0;
                const isOpen = open === c.chapter;
                return (
                  <Fragment key={c.chapter}>
                    <tr className={isOpen ? "cov-open" : undefined}>
                      <td>
                        {c.figures > 0 ? (
                          <button type="button" className="cov-chapter" aria-expanded={isOpen}
                            onClick={() => setOpen(isOpen ? null : c.chapter)}>
                            <span aria-hidden="true">{isOpen ? "▾" : "▸"}</span> {c.label}
                          </button>
                        ) : (
                          <span className="cov-chapter-static">{c.label}</span>
                        )}
                        {gap && <span className="chip cov-gap">No figures</span>}
                      </td>
                      <td className="num">{c.pages}</td>
                      <td className="num">{c.figures}</td>
                      <td className="num">{c.figures ? `${c.bound} of ${c.figures}` : "–"}</td>
                      <td className={`num ${c.needs_review ? "cov-warn" : ""}`}>{c.needs_review}</td>
                      <td className={`num ${c.reported ? "cov-warn" : ""}`}>{c.reported}</td>
                    </tr>
                    {isOpen && (
                      <tr className="cov-detail">
                        <td colSpan={6}>
                          <ChapterFigures handbookId={book.id} chapter={c.chapter} onSessionExpired={onSessionExpired} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ChapterFigures({ handbookId, chapter, onSessionExpired }) {
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    api(`/admin/coverage/${encodeURIComponent(handbookId)}/chapters/${encodeURIComponent(chapter)}`, {
      signal: controller.signal, onSessionExpired,
    })
      .then((data) => setState({ status: "ready", data }))
      .catch((e) => {
        if (e.name !== "AbortError" && e.status !== 401) setState({ status: "error", error: e.message });
      });
    return () => controller.abort();
  }, [handbookId, chapter, onSessionExpired]);

  if (state.status === "loading") return <Skeleton rows={2} label="Loading the figures…" />;
  if (state.status === "error") return <p className="notice notice-error" role="alert">{state.error}</p>;
  const problems = state.data.figures.filter((f) => f.needs_review || f.open_reports || f.status !== "bound").length;
  return (
    <div className="cov-figures">
      <p className="muted">
        {state.data.figures.length} figures{problems ? `, ${problems} to look at first` : ", none needs a check"}.
      </p>
      <ul>
        {state.data.figures.map((f) => (
          <li key={f.id} className="cov-figure">
            <a href={f.image_url} target="_blank" rel="noopener noreferrer" className="cov-thumb">
              <LazyImage src={f.thumbnail_url || f.image_url} alt="" />
            </a>
            <div className="cov-figure-text">
              <p className="cov-figure-caption">{f.caption}</p>
              <p className="plate-source">Page {f.printed_page}</p>
              <p className="cov-chips">
                {f.status !== "bound" && <span className="chip chip-failed">No caption</span>}
                {f.needs_review && <span className="chip chip-queued">To review</span>}
                {f.open_reports > 0 && (
                  <a className="chip chip-failed" href="#/admin/qa">
                    Reported {f.open_reports > 1 ? `${f.open_reports} times` : "once"}, open the QA queue
                  </a>
                )}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
