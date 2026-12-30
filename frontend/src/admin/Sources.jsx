import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { LogoMark } from "../Logo.jsx";
import Skeleton from "../Skeleton.jsx";
import { toast } from "../toast.js";
import PageHead from "./PageHead.jsx";
import { ConfirmModal, FlightPath, Modal, Numbers, StatusChip } from "./ui.jsx";
import "./sources.css";

// Sources panel (P7-40; FR-001, FR-008, UC-01, UC-10, BR-001).
//   - the library: every handbook in the database with its status, pages, figures, figures to review,
//     licence and source (BR-001); while a job runs on it, its progress is on the handbook itself
//   - "Add a handbook" (button, or a PDF dropped on the page's last card): upload the PDF with its
//     source URL, licence and retrieval date; the server checks it and runs the ingestion in the
//     background (POST /admin/documents -> 202 + job id)
//   - the activity: ingestion and re-index jobs, followed every few seconds while one is queued or
//     running, with the extraction report, or the error of the failed step
//   - Re-index one handbook or all of them (POST /admin/reindex)
const POLL_MS = 3000;
const DEFAULT_LICENCE = "Public domain (U.S. Government work)";
const JOBS_SHOWN = 6;

export default function Sources({ page, onSessionExpired }) {
  const [data, setData] = useState(null);     // { documents, jobs }
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(null); // null | { file }: the upload window
  const [asking, setAsking] = useState(null); // id of the handbook (or "ALL") whose re-index is being confirmed

  const running = useRef(new Set()); // ids of the jobs that were queued or running at the last look

  const load = useCallback(async (quiet = false) => {
    try {
      const next = await api("/admin/documents", { quiet, onSessionExpired });
      setData(next);
      // A job that was running and has now ended is announced, wherever the page is scrolled to.
      for (const job of next.jobs) {
        if (!running.current.has(job.id)) continue;
        if (job.status === "done") toast(`${jobTitle(job)}: finished.`, { kind: "good" });
        if (job.status === "failed") toast(`${jobTitle(job)}: failed. The error is under Activity.`, { kind: "error", duration: 0 });
      }
      running.current = new Set(next.jobs.filter(isActive).map((j) => j.id));
      setError("");
    } catch (e) {
      if (e.status !== 401) setError(e.message);
    }
  }, [onSessionExpired]);

  useEffect(() => {
    load();
  }, [load]);

  const active = data?.jobs?.some(isActive);
  useEffect(() => {
    if (!active) return undefined;
    const timer = setInterval(() => load(true), POLL_MS);
    return () => clearInterval(timer);
  }, [active, load]);

  async function reindex(handbookId) {
    try {
      await api("/admin/reindex", { method: "POST", json: { handbook_id: handbookId }, onSessionExpired });
      toast(`Re-index of ${handbookId === "ALL" ? "every handbook" : handbookId} started.`);
      load();
    } catch (e) {
      if (e.status !== 401) toast(e.message, { kind: "error", duration: 0 });
    }
  }

  return (
    <section className="admin-page dash-page">
      <PageHead page={page}>
        <button type="button" className="btn btn-quiet btn-small" onClick={() => setAsking("ALL")} disabled={!data?.documents?.length || active}>
          Re-index all
        </button>
        <button type="button" className="btn btn-small" onClick={() => setAdding({ file: null })}>Add a handbook</button>
      </PageHead>

      {error && <p className="notice notice-error" role="alert">{error}</p>}
      {!data && !error && <Skeleton kind="dashboard" label="Loading the handbooks…" />}

      {data && (
        <>
          <Totals documents={data.documents} />
          <div className="src-layout">
            <section aria-label="Handbooks">
              <ul className="src-library stagger">
                {data.documents.map((d) => (
                  <Handbook key={d.id} book={d} busy={active}
                    job={data.jobs.find((j) => isActive(j) && (j.document_id === d.id || j.document_id === "ALL"))}
                    onReindex={() => setAsking(d.id)} />
                ))}
                <li className="src-add"><AddTile first={data.documents.length === 0} onPick={(file) => setAdding({ file })} /></li>
              </ul>
            </section>
            <Activity jobs={data.jobs} />
          </div>
        </>
      )}

      {adding && (
        <UploadWindow
          initialFile={adding.file}
          onSessionExpired={onSessionExpired}
          onClose={() => setAdding(null)}
          onStarted={(id) => {
            setAdding(null);
            toast(`${id} was uploaded. Its ingestion runs in the background.`, { kind: "good" });
            load();
          }}
        />
      )}
      {asking && (
        <ConfirmModal title={asking === "ALL" ? "Re-index every handbook?" : `Re-index ${asking}?`} action="Re-index"
          onConfirm={() => reindex(asking)} onClose={() => setAsking(null)}>
          The search index is built again from the stored figures. Learners keep using the current one until the new one is ready.
        </ConfirmModal>
      )}
    </section>
  );
}

function Totals({ documents }) {
  const sum = (key) => documents.reduce((n, d) => n + (d[key] || 0), 0);
  const searchable = documents.filter((d) => d.searchable).length;
  const review = sum("needs_review");
  return (
    <Numbers items={[
      { label: "Handbooks", value: documents.length, note: searchable === documents.length ? "All searchable" : `${searchable} searchable` },
      { label: "Pages", value: sum("pdf_pages"), note: "In the PDF files" },
      { label: "Figures", value: sum("figures"), note: "Extracted and stored" },
      { label: "To review", value: review, note: review ? "Open the QA queue" : "Nothing marked", href: review ? "#/admin/qa" : null },
    ]} />
  );
}

function Handbook({ book, job, busy, onReindex }) {
  return (
    <li className="src-book">
      <div className="src-cover" aria-hidden="true">
        <LogoMark size={30} />
        <span>{book.id}</span>
      </div>
      <div className="src-main">
        <div className="src-title">
          <h2>{book.title}</h2>
          <StatusChip status={book.searchable ? "searchable" : book.status === "loaded" && !book.licence ? "no-licence" : book.status} />
        </div>
        <p className="src-id num">{book.id}</p>
        <dl className="src-stats">
          <div><dt>Pages</dt><dd>{book.pdf_pages ?? "–"}</dd></div>
          <div><dt>Figures</dt><dd>{book.figures}</dd></div>
          <div><dt>To review</dt><dd className={book.needs_review ? "src-warn" : undefined}>{book.needs_review}</dd></div>
        </dl>
        <p className="src-meta">
          {book.licence || <strong className="text-danger">Licence missing: never searchable until it is known.</strong>}
          {book.retrieved_at && <><br />Retrieved {formatDate(book.retrieved_at)}</>}
          {book.source_url && <>{book.retrieved_at ? " from the " : <br />}<a href={book.source_url} target="_blank" rel="noopener noreferrer">{book.retrieved_at ? "source" : "Open the source"}</a></>}
        </p>
      </div>
      {job ? (
        <FlightPath done={job.steps_done} total={job.steps_total} step={job.step} queued={job.status === "queued"} />
      ) : (
        <div className="src-actions">
          <a className="btn btn-quiet btn-small" href="#/admin/coverage">See coverage</a>
          <button type="button" className="btn btn-quiet btn-small" onClick={onReindex} disabled={busy}>Re-index</button>
        </div>
      )}
    </li>
  );
}

// Figures the loader left out (ingestion/load_db.py). Jobs run before this list existed have none.
function Skipped({ title, figures }) {
  if (!figures?.length) return null;
  return <p className="src-job-line">{title} ({figures.length}): {figures.join(", ")}</p>;
}

// Click it, or drop a PDF on it: the upload window opens with the file already chosen.
function AddTile({ first, onPick }) {
  const drop = useDrop(onPick);
  return (
    <button type="button" className={`src-drop ${drop.over ? "src-drop-over" : ""}`} onClick={() => onPick(null)} {...drop.handlers}>
      <span className="src-drop-plus" aria-hidden="true">+</span>
      <strong>{first ? "Add your first handbook" : "Add a handbook"}</strong>
      <span>Drop an FAA PDF here, or click to choose one</span>
    </button>
  );
}

function useDrop(onFile) {
  const [over, setOver] = useState(false);
  return {
    over,
    handlers: {
      onDragOver: (e) => { e.preventDefault(); setOver(true); },
      onDragLeave: () => setOver(false),
      onDrop: (e) => {
        e.preventDefault();
        setOver(false);
        const file = e.dataTransfer.files?.[0];
        if (!file) return;
        if (/\.pdf$/i.test(file.name)) onFile(file);
        else toast(`${file.name} is not a PDF file.`, { kind: "error" });
      },
    },
  };
}

const isActive = (job) => job.status === "running" || job.status === "queued";

function jobTitle(job) {
  if (job.title !== "Re-index") return `${job.document_id}, ${job.title}`;
  return `Re-index ${job.document_id === "ALL" ? "all handbooks" : job.document_id}`;
}

function Activity({ jobs }) {
  const [all, setAll] = useState(false);
  const shown = all ? jobs : jobs.slice(0, JOBS_SHOWN);
  return (
    <section className="dash-panel src-activity">
      <div className="dash-panel-head"><h2>Activity</h2></div>
      {jobs.length === 0 ? (
        <p className="muted src-quiet">No flight logged yet. Adding a handbook or re-indexing shows up here, step by step.</p>
      ) : (
        <ol className="src-jobs">{shown.map((j) => <Job key={j.id} job={j} />)}</ol>
      )}
      {jobs.length > JOBS_SHOWN && (
        <button type="button" className="btn-text" onClick={() => setAll(!all)}>{all ? "Show less" : `Show all ${jobs.length}`}</button>
      )}
    </section>
  );
}

function Job({ job }) {
  const report = job.report;
  return (
    <li className={`src-job src-job-${job.status}`}>
      <div className="src-job-head">
        <strong>{jobTitle(job)}</strong>
        <StatusChip status={job.status} />
      </div>
      <p className="src-job-line">
        {job.status === "done" && job.finished_at ? `Finished ${formatDateTime(job.finished_at)}` : `Started ${formatDateTime(job.created_at)}`}
        {job.email ? ` by ${job.email}` : ""}
      </p>
      {isActive(job) && <FlightPath done={job.steps_done} total={job.steps_total} step={job.step} queued={job.status === "queued"} />}
      {job.status === "failed" && (
        <details className="src-job-more src-job-error">
          <summary>{job.step ? `Failed at "${job.step}"` : "Failed"}, show the error</summary>
          <pre>{job.error}</pre>
        </details>
      )}
      {report && (
        <details className="src-job-more">
          <summary>{report.figures_bound_to_caption} figures extracted, show the report</summary>
          <dl>
            <dt>PDF pages</dt><dd>{report.pdf_pages}</dd>
            <dt>Captions found</dt><dd>{report.captions_found}</dd>
            <dt>Figures bound to a caption</dt><dd>{report.figures_bound_to_caption}</dd>
            <dt>Regions without caption</dt><dd>{report.unbound_regions}</dd>
            <dt>Flagged for review</dt><dd>{report.bound_figures_flagged_for_review}</dd>
          </dl>
        </details>
      )}
      {report && <Skipped title="Not loaded, no picture found" figures={report.skipped_without_picture} />}
      {report && <Skipped title="Not loaded, figure number already used" figures={report.skipped_repeated_number} />}
    </li>
  );
}

function suggestedId(file) {
  return file ? file.name.replace(/\.pdf$/i, "") : ""; // "FAA-H-8083-3C.pdf" -> "FAA-H-8083-3C"
}

function UploadWindow({ initialFile, onStarted, onClose, onSessionExpired }) {
  const [file, setFile] = useState(initialFile);
  const [fields, setFields] = useState({
    id: suggestedId(initialFile), title: "", source_url: "https://www.faa.gov/regulations_policies/handbooks_manuals/aviation",
    licence: DEFAULT_LICENCE, retrieved_at: new Date().toISOString().slice(0, 10),
  });
  const [progress, setProgress] = useState(null); // 0..100 while uploading
  const [error, setError] = useState("");
  const xhr = useRef(null);

  const set = (name) => (e) => setFields({ ...fields, [name]: e.target.value });

  function pick(f) {
    setFile(f);
    setError("");
    if (f && !fields.id) setFields({ ...fields, id: suggestedId(f) });
  }
  const drop = useDrop(pick);

  function submit(event) {
    event.preventDefault();
    if (!file) return setError("Choose the PDF file of the handbook.");
    setError("");
    const form = new FormData();
    form.append("file", file);
    Object.entries(fields).forEach(([k, v]) => form.append(k, v.trim()));
    // XMLHttpRequest instead of fetch: it reports the upload progress (handbooks are up to ~200 MB).
    const request = new XMLHttpRequest();
    xhr.current = request;
    request.open("POST", "/admin/documents");
    request.upload.onprogress = (e) => e.lengthComputable && setProgress(Math.round((e.loaded / e.total) * 100));
    request.onload = () => {
      setProgress(null);
      if (request.status === 401) return onSessionExpired?.();
      let body = null;
      try { body = JSON.parse(request.responseText); } catch { /* not JSON */ }
      if (request.status === 202) return onStarted(fields.id.trim());
      const detail = typeof body?.detail === "string" ? body.detail : `the server answered with an error (${request.status})`;
      setError(`The handbook was not added: ${detail}.`);
    };
    request.onerror = () => {
      setProgress(null);
      setError("Could not reach the server. Nothing was added; try again.");
    };
    request.onabort = () => setProgress(null);
    setProgress(0);
    request.send(form);
  }

  useEffect(() => () => xhr.current?.abort(), []);
  const uploading = progress !== null;

  return (
    <Modal title="Add a handbook" onClose={onClose} locked={uploading}>
      <form className="src-form" onSubmit={submit}>
        <label className={`src-file ${drop.over ? "src-drop-over" : ""}`} {...(uploading ? {} : drop.handlers)}>
          <input type="file" className="visually-hidden" accept="application/pdf,.pdf" disabled={uploading}
            onChange={(e) => e.target.files?.[0] && pick(e.target.files[0])} />
          {file ? (
            <><strong>{file.name}</strong><span className="num">{(file.size / 1048576).toFixed(1)} MB. Click to choose another file.</span></>
          ) : (
            <><strong>Drop the PDF here, or click to choose it</strong><span>From the FAA website</span></>
          )}
        </label>
        <label className="field">
          Handbook id
          <input value={fields.id} onChange={set("id")} placeholder="FAA-H-8083-3C" pattern="[A-Za-z0-9][A-Za-z0-9._\-]{2,59}" required disabled={uploading} />
          <span className="field-hint">As printed on the FAA cover</span>
        </label>
        <label className="field">
          Title
          <input value={fields.title} onChange={set("title")} placeholder="Airplane Flying Handbook" maxLength={300} required disabled={uploading} />
        </label>
        <label className="field src-wide">
          Source address
          <input type="url" value={fields.source_url} onChange={set("source_url")} required disabled={uploading} />
        </label>
        <label className="field">
          Licence
          <input value={fields.licence} onChange={set("licence")} maxLength={300} required disabled={uploading} />
          <span className="field-hint">Without a known licence it is never searchable</span>
        </label>
        <label className="field">
          Retrieved on
          <input type="date" value={fields.retrieved_at} max={new Date().toISOString().slice(0, 10)} onChange={set("retrieved_at")} required disabled={uploading} />
        </label>
        {error && <p className="notice notice-error src-wide" role="alert">{error}</p>}
        <div className="modal-actions src-wide">
          {uploading && (
            <span className="src-upload" role="status">
              <span className="bar"><span style={{ width: `${progress}%` }} /></span>
              <span className="num">{progress}%</span>
            </span>
          )}
          <button type="button" className="btn btn-quiet" onClick={() => (uploading ? xhr.current.abort() : onClose())}>
            {uploading ? "Stop the upload" : "Cancel"}
          </button>
          <button type="submit" className="btn" disabled={uploading}>{uploading ? "Uploading…" : "Upload and process"}</button>
        </div>
      </form>
    </Modal>
  );
}

function formatDate(value) {
  return new Date(value).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function formatDateTime(value) {
  return value ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
}
