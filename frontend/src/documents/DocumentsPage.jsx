import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Skeleton from "../Skeleton.jsx";
import { toast } from "../toast.js";
import DocumentCard from "./DocumentCard.jsx";
import "./documents.css";

// Files that need no topic: [kind, label]
const LISTS = [["figures", "All figures"]];
const REPORTS = [["usage", "Usage, last 30 days"], ["handbooks", "Handbook quality"]];

// #/documents: every file made for the user, by the chat or here, and a quick way to make one
// (backend/documents.py). The chat is the main way: "make me a quiz on wing flaps".
export default function DocumentsPage({ admin, onSessionExpired }) {
  const [documents, setDocuments] = useState(null); // null while loading, "error" if not loaded
  const [topic, setTopic] = useState("");
  const [making, setMaking] = useState(null);       // the kind being made
  const [error, setError] = useState("");
  const [newest, setNewest] = useState(null);
  const here = useRef(true);

  async function load() {
    try {
      setDocuments((await api("/documents", { quiet: true, onSessionExpired })).documents);
    } catch {
      setDocuments((list) => (Array.isArray(list) ? list : "error"));
    }
  }
  useEffect(() => {
    here.current = true;
    load();
    return () => { here.current = false; };
  }, []);

  // If the user leaves the page meanwhile, the file is still made, and a toast tells it.
  async function make(kind) {
    const needsTopic = kind === "study-guide" || kind === "quiz";
    if (needsTopic && topic.trim().length < 2) return setError("Please type a topic first.");
    setMaking(kind);
    setError("");
    try {
      const made = await api("/documents", {
        method: "POST", json: { kind, topic: needsTopic ? topic.trim() : null }, quiet: true, onSessionExpired,
      });
      if (!here.current) return toast(`${made.title} is ready in Documents.`, { kind: "good", id: "document" });
      setNewest(made.id);
      if (needsTopic) setTopic("");
      await load();
    } catch (e) {
      if (e.status === 401) return undefined;
      if (here.current) setError(e.message);
      else toast(e.message, { kind: "error", id: "document" });
    }
    if (here.current) setMaking(null);
    return undefined;
  }

  async function remove(id) {
    try {
      await api(`/documents/${id}`, { method: "DELETE", onSessionExpired });
    } catch (e) {
      if (e.status !== 401) toast(e.message, { kind: "error", id: "document" });
    }
    load();
  }

  const button = ([kind, label]) => (
    <button key={kind} type="button" className="btn btn-quiet btn-small" disabled={Boolean(making)} onClick={() => make(kind)}>
      {making === kind ? "Creating…" : label}
    </button>
  );

  return (
    <div className="documents page-enter">
      <header>
        {!admin && <a className="doc-back" href="#/chat">← Chat</a>}
        <h1>Documents</h1>
        <p className="muted">Ask for a document in the chat, for example “make me a quiz on wing flaps”, or create one here.</p>
      </header>

      <section className="doc-create" aria-label="Create a document">
        <form onSubmit={(e) => { e.preventDefault(); if (!making) make("study-guide"); }}>
          <input aria-label="Topic" value={topic} maxLength={120} placeholder="Topic, for example: altimeter"
            onChange={(e) => { setTopic(e.target.value); setError(""); }} />
          <button type="submit" className="btn" disabled={Boolean(making)}>{making === "study-guide" ? "Writing…" : "Study guide"}</button>
          <button type="button" className="btn" disabled={Boolean(making)} onClick={() => make("quiz")}>{making === "quiz" ? "Writing…" : "Quiz"}</button>
        </form>
        <div className="doc-more">
          <span className="muted">Excel:</span>
          {[...LISTS, ...(admin ? REPORTS : [])].map(button)}
        </div>
        {making && <p className="muted" role="status">Creating your document. It usually takes less than a minute.</p>}
        {error && <p className="notice notice-error" role="alert">{error}</p>}
      </section>

      <section aria-labelledby="doc-list-title">
        <h2 id="doc-list-title">Your documents</h2>
        {documents === null ? <Skeleton rows={3} label="Loading your documents…" />
          : documents === "error" ? (
            <p className="muted">Your documents could not be loaded. <button type="button" className="btn-text" onClick={load}>Try again</button></p>
          ) : documents.length === 0 ? <p className="doc-none muted">Nothing here yet. The files you create are kept here.</p>
          : (
            <ul className="doc-list">
              {documents.map((d) => (
                <li key={d.id}>
                  <DocumentCard document={d} isNew={d.id === newest} onSessionExpired={onSessionExpired}>
                    <Delete title={d.title} onConfirm={() => remove(d.id)} />
                  </DocumentCard>
                </li>
              ))}
            </ul>
          )}
      </section>
      <p className="muted doc-foot">Training use only. The 50 most recent documents are kept.</p>
    </div>
  );
}

function Delete({ title, onConfirm }) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return <button type="button" className="btn-text" aria-label={`Delete ${title}`} onClick={() => setAsking(true)}>Delete</button>;
  }
  return (
    <span className="doc-confirm" role="group" aria-label={`Delete ${title} for good?`}>
      <button type="button" className="btn-text doc-yes" onClick={onConfirm}>Delete for good</button>
      <button type="button" className="btn-text" autoFocus onClick={() => setAsking(false)}>Keep</button>
    </span>
  );
}
