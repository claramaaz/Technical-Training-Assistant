import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CloseIcon, Icon } from "../TopNav.jsx";

// The saved chats (FR-009): "New chat" and the list, last used first. On a wide screen it stays beside
// the conversation; on a small one two buttons in the header open the same list over it (a dialog: Escape
// and focus work) and start a new chat, so both stay in reach however long the conversation is.
//   actions  the place in the header for these buttons, null while another page is open
//   chats   [{ id, title, updated_at }], null while loading, "error" if it could not be loaded
export default function ChatHistory({ actions, chats, currentId, onOpen, onNew, onDelete, onRetry }) {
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
      {actions && createPortal(
        <>
          <button type="button" className="icon-btn" aria-label="Previous chats" title="Previous chats" aria-haspopup="dialog"
            onClick={() => dialog.current.showModal()}>
            <Icon><path d="M3.500 12a8.500 8.500 0 1 0 2.600-6.100L3.500 8.400M3.500 3.500v4.900h4.900M12 7.500V12l3 2" /></Icon>
            <span className="action-text">Previous chats</span>
          </button>
          <button type="button" className="icon-btn" aria-label="New chat" title="New chat" onClick={onNew}>
            <Icon><path d="M12 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-7M18.500 3.500a1.800 1.800 0 0 1 2.500 2.500L13 14l-3.500 1 1-3.500z" /></Icon>
            <span className="action-text">New chat</span>
          </button>
        </>, actions)}
      <dialog ref={dialog} className="drawer drawer-right" aria-label="Previous chats"
        onClick={(e) => e.target === dialog.current && close()}>
        <div className="drawer-inner">
          <div className="drawer-head">
            <h2>Previous chats</h2>
            <button type="button" className="icon-btn" onClick={close} aria-label="Close"><CloseIcon /></button>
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
