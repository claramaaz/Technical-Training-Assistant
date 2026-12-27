import { useEffect, useRef } from "react";

// Pieces shared by the admin pages (admin.css).
//   Numbers      the strip of key numbers under the title: [{ label, value, note, tone, href }]
//   StatusChip   a status as a word, the colour only helps
//   Modal        a window over the page (dialog: Escape and focus work); onClose is not called while locked
//   ConfirmModal asks before something that is long or removes a figure
//   FlightPath   progress as a flight: one waypoint per step, the plane is over the current one

export function Numbers({ items }) {
  return (
    <dl className="dash-numbers stagger" style={{ "--count": items.length }}>
      {items.map((n) => (
        <div key={n.label} className="dash-number">
          <dt>{n.label}</dt>
          <dd className="dash-value">{typeof n.value === "number" ? n.value.toLocaleString() : n.value}</dd>
          <dd className={`dash-change ${n.tone ? `dash-${n.tone}` : ""}`}>
            {n.href ? <a href={n.href}>{n.note}</a> : n.note}
          </dd>
        </div>
      ))}
    </dl>
  );
}

const STATUS_LABELS = {
  searchable: "Searchable", loaded: "Loaded", loading: "Loading", queued: "Queued", running: "Running", done: "Done",
  failed: "Failed", "no-licence": "Licence missing",
};

export function StatusChip({ status }) {
  return <span className={`chip chip-${status}`}>{STATUS_LABELS[status] || status}</span>;
}

export function Modal({ title, onClose, locked = false, className = "", children }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  const close = () => !locked && onClose();
  return (
    <dialog ref={ref} className={`modal ${className}`} aria-labelledby="modal-title"
      onCancel={(e) => { e.preventDefault(); close(); }}
      onMouseDown={(e) => e.target === ref.current && close()}>
      <div className="modal-inner">
        <header className="modal-head">
          <h2 id="modal-title">{title}</h2>
          <button type="button" className="modal-close" onClick={close} disabled={locked} aria-label="Close">×</button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

export function ConfirmModal({ title, children, action, danger = false, onConfirm, onClose }) {
  return (
    <Modal title={title} onClose={onClose} className="modal-small">
      <p className="modal-text">{children}</p>
      <div className="modal-actions">
        <button type="button" className="btn btn-quiet" onClick={onClose} autoFocus>Cancel</button>
        <button type="button" className={`btn ${danger ? "btn-danger" : ""}`} onClick={() => { onClose(); onConfirm(); }}>{action}</button>
      </div>
    </Modal>
  );
}

export function FlightPath({ done, total, step, queued }) {
  const steps = Math.max(1, total || 1);
  const at = Math.min(done, steps);
  const left = (i) => `${(i / steps) * 100}%`;
  const text = queued ? "Waiting to start" : `Step ${Math.min(done + 1, steps)} of ${steps}${step ? `: ${step}` : ""}`;
  return (
    <div className="flight">
      <div className="flight-line" role="progressbar" aria-label="Progress" aria-valuemin={0} aria-valuemax={steps} aria-valuenow={at} aria-valuetext={text}>
        <span className="flight-flown" style={{ width: left(at) }} />
        {Array.from({ length: steps + 1 }, (_, i) => (
          <i key={i} className={i <= at ? "flight-past" : undefined} style={{ left: left(i) }} />
        ))}
        <svg className="flight-plane" style={{ left: left(at) }} width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M22 12c0-.9-1-1.5-2.200-1.500H15L9.500 2.500H7.300l2.600 8H5.200L3.300 8H1.600l1.200 4-1.200 4h1.700l1.900-2.500h4.700l-2.600 8h2.200l5.500-8h4.800C21 13.500 22 12.900 22 12Z" />
        </svg>
      </div>
      <p className="flight-text num">{text}</p>
    </div>
  );
}
