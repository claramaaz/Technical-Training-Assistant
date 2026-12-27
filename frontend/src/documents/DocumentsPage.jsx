import { useEffect, useId, useRef, useState } from "react";
import { api, download } from "../api.js";
import { toast } from "../toast.js";
import "./documents.css";

const TOPICS = ["Pitot-static system", "Altimeter", "Carburetor icing", "Wing flaps"];
const PERIODS = [["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last 365 days"]];

// Word and Excel files made from the handbooks and the user's chats (backend/documents.py). #/documents
export default function DocumentsPage({ admin, onSessionExpired }) {
  return (
    <div className="documents page-enter">
      <header>
        {!admin && <a className="doc-back" href="#/chat">← Back to the chat</a>}
        <h1>Documents</h1>
        <p className="muted">
          Download files to study, print or share. Everything comes from the FAA handbooks, with the page to check it.
        </p>
      </header>
      <div className="doc-grid">
        <FromTopic onSessionExpired={onSessionExpired} />
        <FromChat onSessionExpired={onSessionExpired} />
        <Card format="Excel" title="Figure index" path="/documents/figures" onSessionExpired={onSessionExpired}>
          <p>Every handbook figure with its caption and page, and a link to the FAA document. Filter it by handbook or chapter.</p>
        </Card>
      </div>
      {admin && (
        <>
          <h2>Admin reports</h2>
          <div className="doc-grid">
            <Usage onSessionExpired={onSessionExpired} />
            <Card format="Excel" title="Handbook report" path="/admin/reports/handbooks" onSessionExpired={onSessionExpired}>
              <p>Pages, figures and captions of each handbook and chapter, and the list of figures that need a check.</p>
            </Card>
          </div>
        </>
      )}
      <p className="muted doc-foot">Training use only. The documents are not operational aviation guidance.</p>
    </div>
  );
}

// One request at a time per card. If the user leaves the page meanwhile, the file still arrives and a
// failure is told in a toast.
function useDownload(onSessionExpired) {
  const [state, setState] = useState({ busy: null, error: "" });
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => { here.current = false; };
  }, []);
  async function start(key, path, options) {
    setState({ busy: key, error: "" });
    let error = "";
    try {
      toast(`${await download(path, { ...options, onSessionExpired })} was downloaded.`, { kind: "good", id: "document" });
    } catch (e) {
      if (e.status !== 401) error = e.message;
      if (error && !here.current) toast(error, { kind: "error", id: "document" });
    }
    if (here.current) setState({ busy: null, error });
  }
  return { ...state, start };
}

function Card({ format, title, path, disabled = false, onSessionExpired, children }) {
  const { busy, error, start } = useDownload(onSessionExpired);
  return (
    <Frame format={format} title={title} error={error}>
      {children}
      <div className="doc-actions">
        <button type="button" className="btn" disabled={disabled || Boolean(busy)} onClick={() => start("file", path)}>
          {busy ? "Preparing…" : `Download ${format}`}
        </button>
      </div>
    </Frame>
  );
}

function Frame({ format, title, error, wide, children }) {
  const id = useId();
  return (
    <section className={`doc-card ${wide ? "doc-wide" : ""}`} aria-labelledby={id}>
      <div className="doc-head">
        <h3 id={id}>{title}</h3>
        <span className={`doc-format doc-${format.toLowerCase()}`}>{format}</span>
      </div>
      {children}
      {error && <p className="notice notice-error" role="alert">{error}</p>}
    </section>
  );
}

function FromTopic({ onSessionExpired }) {
  const [topic, setTopic] = useState("");
  const { busy, error, start } = useDownload(onSessionExpired);
  const make = (kind) => start(kind, `/documents/${kind}`, { method: "POST", json: { topic: topic.trim() }, quiet: true });
  const ready = topic.trim().length >= 2 && !busy;
  return (
    <Frame format="Word" title="Learn a topic" error={error} wide>
      <p>
        A <strong>study guide</strong> explains the topic in a few sections, with figures and sources.
        A <strong>quiz</strong> has multiple-choice questions to print, with the answers and where to check them at the end.
      </p>
      <form onSubmit={(e) => { e.preventDefault(); if (ready) make("study-guide"); }}>
        <label className="field">
          Topic
          <input value={topic} maxLength={120} placeholder="For example: vertical speed indicator" onChange={(e) => setTopic(e.target.value)} />
        </label>
        <div className="doc-topics" role="group" aria-label="Example topics">
          {TOPICS.map((t) => <button key={t} type="button" className="btn-text" onClick={() => setTopic(t)}>{t}</button>)}
        </div>
        <div className="doc-actions">
          <button type="submit" className="btn" disabled={!ready}>{busy === "study-guide" ? "Writing the guide…" : "Create study guide"}</button>
          <button type="button" className="btn btn-quiet" disabled={!ready} onClick={() => make("quiz")}>
            {busy === "quiz" ? "Writing the quiz…" : "Create quiz"}
          </button>
          {busy && <span className="muted" role="status">Usually less than a minute.</span>}
        </div>
      </form>
    </Frame>
  );
}

function FromChat({ onSessionExpired }) {
  const [chats, setChats] = useState(null); // null while loading, "error" if they could not be loaded
  const [id, setId] = useState("");
  useEffect(() => {
    api("/chats", { quiet: true, onSessionExpired })
      .then(({ chats: list }) => {
        setChats(list);
        setId((list.find((c) => c.id === openChat()) || list[0])?.id || "");
      })
      .catch(() => setChats("error"));
  }, [onSessionExpired]);
  return (
    <Card format="Word" title="Study notes from a chat" path={`/documents/chat/${id}`} disabled={!id} onSessionExpired={onSessionExpired}>
      <p>The questions and answers of one of your chats, with the figures and the list of sources.</p>
      {chats === "error" ? <p className="muted">Your chats could not be loaded. Open this page again to retry.</p>
        : chats?.length === 0 ? <p className="muted">You have no saved chat yet. <a href="#/chat">Ask a question</a> first.</p>
        : (
          <label className="field">
            Chat
            <select value={id} disabled={!chats} onChange={(e) => setId(e.target.value)}>
              {(chats || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </select>
          </label>
        )}
    </Card>
  );
}

function Usage({ onSessionExpired }) {
  const [days, setDays] = useState("30");
  const day = (back) => new Date(Date.now() - back * 86400000).toISOString().slice(0, 10); // UTC, as in Analytics
  return (
    <Card format="Excel" title="Usage report" path={`/admin/reports/usage?from=${day(days - 1)}&to=${day(0)}`} onSessionExpired={onSessionExpired}>
      <p>Questions per day with a chart, speed, ratings, and the questions that had no answer, failed or were rated bad.</p>
      <label className="field">
        Period
        <select value={days} onChange={(e) => setDays(e.target.value)}>
          {PERIODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
    </Card>
  );
}

function openChat() {
  try {
    return sessionStorage.getItem("flightwise-chat"); // written by ChatPage.jsx
  } catch {
    return null;
  }
}
