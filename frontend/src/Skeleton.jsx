// Placeholder with the shape of what is loading. The label is read by screen readers.
//   kind: rows (a list of cards) | dashboard (tiles and a chart) | answer (text and a figure)
export default function Skeleton({ kind = "rows", rows = 4, label = "Loading…" }) {
  return (
    <div className="page-enter">
      <span className="visually-hidden" role="status">{label}</span>
      <div aria-hidden="true">
        {kind === "dashboard" && (
          <>
            <div className="tiles">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="sk sk-tile" />)}</div>
            <div className="sk sk-panel" />
          </>
        )}
        {kind === "rows" && (
          <div className="sk-stack">{Array.from({ length: rows }, (_, i) => <div key={i} className="sk sk-row" />)}</div>
        )}
        {kind === "answer" && (
          <div className="sk-stack">
            {["96%", "88%", "62%"].map((width) => <div key={width} className="sk sk-line" style={{ width }} />)}
            <div className="sk sk-plate" />
          </div>
        )}
      </div>
    </div>
  );
}
