import { useState } from "react";
import { download } from "../api.js";
import { toast } from "../toast.js";
import "./documents.css";

// One file made for the user (backend/documents.py), in the chat and in the list of the Documents page.
//   document   { id, title, details, filename, bytes, created_at }
//   children   more buttons, after Download
export default function DocumentCard({ document, onSessionExpired, isNew = false, children }) {
  const [busy, setBusy] = useState(false);
  const excel = document.filename.endsWith(".xlsx");

  async function save() {
    setBusy(true);
    try {
      await download(`/documents/${document.id}`, { onSessionExpired });
    } catch (error) {
      if (error.status !== 401) toast(error.message, { kind: "error", id: "document" });
    }
    setBusy(false);
  }

  return (
    <div className={`doc-row ${isNew ? "doc-row-new" : ""}`}>
      <span className={`doc-icon ${excel ? "doc-icon-excel" : ""}`} aria-hidden="true">{excel ? "X" : "W"}</span>
      <div className="doc-text">
        <p className="doc-title">{document.title}</p>
        <p className="doc-meta">
          {excel ? "Excel" : "Word"} · {document.details} · {size(document.bytes)} · {when(document.created_at)}
        </p>
      </div>
      <div className="doc-buttons">
        <button type="button" className="btn btn-small" disabled={busy} onClick={save} aria-label={`Download ${document.title}`}>
          {busy ? "Downloading…" : "Download"}
        </button>
        {children}
      </div>
    </div>
  );
}

function size(bytes) {
  return bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1000))} KB` : `${(bytes / 1e6).toFixed(1)} MB`;
}

function when(iso) {
  const date = new Date(iso);
  return date.toDateString() === new Date().toDateString()
    ? date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : date.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
}
