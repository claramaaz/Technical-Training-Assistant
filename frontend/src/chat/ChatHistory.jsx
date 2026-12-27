import { useEffect, useRef, useState } from "react";

// The saved chats (FR-009): "New chat" and the list, last used first. On a wide screen it stays beside
// the conversation; on a small one the same list opens over it (a dialog: Escape and focus work).
//   chats   [{ id, title, updated_at }], null while loading, "error" if it could not be loaded
export default function ChatHistory({ chats, currentId, onOpen, onNew, onDelete, onRetry }) {
  const dialog = useRef(null);
  const close = () => dialog.current?.close();
  const list = (
    <ChatList chats={chats} currentId={currentId} onDelete={onDelete} onRetry={onRetry}
      onOpen={(id) => { close(); onOpen(id); }} />
  );

  return (
    <>
      <aside className="history" aria-label="Your chats">
        <NewChat onClick={onNew} />
        <DocumentsLink />
        {list}
      </aside>
      <div className="history-bar">
        <button type="button" className="btn btn-quiet btn-small" onClick={() => dialog.current.showModal()}>Previous chats</button>
        <DocumentsLink />
        <NewChat onClick={onNew} />
      </div>
      <dialog ref={dialog} className="history-dialog" aria-label="Previous chats"
        onClick={(e) => e.target === dialog.current && close()}>
        <div className="history-dialog-inner">
          <div className="history-dialog-head">
            <h2>Previous chats</h2>
            <button type="button" className="source-close" onClick={close} aria-label="Close">×</button>
          </div>
          {list}
        </div>
      </dialog>
    </>
  );
}

function DocumentsLink() {
  return (
    <a href="#/documents" className="btn btn-quiet btn-small documents-link">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M14 3H6v18h12V7zM14 3v4h4M9 12h6M9 16h6" />
      </svg>
      Documents
    </a>
  );
}

function NewChat({ onClick }) {
  return (
    <button type="button" className="btn btn-small new-chat" onClick={onClick}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true">
        <path d="M12 5v14M5 12h14" />
      </svg>
      New chat
    </button>
  );
}

function ChatList({ chats, currentId, onOpen, onDelete, onRetry }) {
  const [asking, setAsking] = useState(null); // id of the chat whose deletion is being confirmed
  if (chats === null) return <p className="history-note" role="status">Loading your chats…</p>;
  if (chats === "error") {
    return <p className="history-note">Your chats could not be loaded. <button type="button" className="btn-text" onClick={onRetry}>Try again</button></p>;
  }
  if (chats.length === 0) return <p className="history-note">Your chats are saved here, so you can come back to them.</p>;

  return (
    <div className="history-list">
      {groups(chats).map(([label, items]) => (
        <section key={label}>
          <h3>{label}</h3>
          <ul>
            {items.map((c) => (
              <li key={c.id} className={c.id === currentId ? "history-current" : undefined}>
                {asking === c.id ? (
                  <ConfirmDelete onCancel={() => setAsking(null)} onConfirm={() => { setAsking(null); onDelete(c.id); }} />
                ) : (
                  <>
                    <button type="button" className="history-open" title={c.title} onClick={() => onOpen(c.id)}
                      aria-current={c.id === currentId ? "true" : undefined}>{c.title}</button>
                    <button type="button" className="history-delete" aria-label={`Delete chat: ${c.title}`} title="Delete"
                      onClick={() => setAsking(c.id)}>
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
                        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
                      </svg>
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function ConfirmDelete({ onCancel, onConfirm }) {
  const cancel = useRef(null);
  useEffect(() => cancel.current?.focus(), []);
  return (
    <div className="history-confirm" role="group" aria-label="Delete this chat?">
      <span>Delete for good?</span>
      <button type="button" className="btn-text history-yes" onClick={onConfirm}>Delete</button>
      <button ref={cancel} type="button" className="btn-text" onClick={onCancel}>Keep</button>
    </div>
  );
}

// [["Today", [...]], ["Yesterday", [...]], ...], keeping the order of the server.
function groups(chats) {
  const midnight = new Date().setHours(0, 0, 0, 0);
  const out = new Map();
  for (const c of chats) {
    const days = Math.ceil((midnight - new Date(c.updated_at)) / 86400000);
    const label = days <= 0 ? "Today" : days === 1 ? "Yesterday" : days <= 7 ? "Last 7 days" : "Older";
    out.set(label, [...(out.get(label) || []), c]);
  }
  return [...out];
}
