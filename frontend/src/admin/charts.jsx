import { useState } from "react";

// The charts of the analytics page, drawn with HTML and SVG (no chart library).
//   ChartPanel   a card with a title, a legend and a "Table" button: every chart also exists as a table.
//   ColumnChart  one column per row, the series stacked on each other.
//                labels: at most this many labels under the axis (a narrow card has room for 4 dates).
//   LineChart    one line per series; a missing value leaves a gap.
//   BarList      one horizontal bar per category, with its number and its share.
// rows: [{ key, label, name, ... }]   label: under the axis; name: in the tooltip and the table.
// series: [{ key, label, color }]     color: a CSS variable of analytics.css.

export function ChartPanel({ title, note, series, columns, rows, className = "", empty, children }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className={`dash-panel ${className}`}>
      <div className="dash-panel-head">
        <h2>{title}</h2>
        {!empty && (
          <button type="button" className="btn-text an-table-btn" aria-pressed={asTable} aria-label={`${title}: show as a table`} onClick={() => setAsTable(!asTable)}>
            {asTable ? "Chart" : "Table"}
          </button>
        )}
      </div>
      {empty ? (
        <p className="an-none">{empty}</p>
      ) : asTable ? (
        <div className="an-table">
          <table className="table">
            <thead>
              <tr>{columns.map((c, i) => <th key={c.label} className={i ? "num" : undefined}>{c.label}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}>{columns.map((c, i) => <td key={c.label} className={i ? "num" : undefined}>{c.value(r)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          {(series || note) && (
            <div className="an-legend">
              {series?.map((s) => (
                <span key={s.key}><i style={{ background: s.color }} />{s.label}</span>
              ))}
              {note && <span className="an-note">{note}</span>}
            </div>
          )}
          {children}
        </>
      )}
    </section>
  );
}

export function ColumnChart({ rows, series, tip, labels }) {
  const max = Math.max(1, ...rows.map((r) => series.reduce((sum, s) => sum + r[s.key], 0)));
  const scale = wholeScale(max);
  return (
    <Plot rows={rows} scale={scale} format={String} tip={tip} labels={labels}>
      {(r) => (
        <span className="an-stack">
          {series.filter((s) => r[s.key] > 0).map((s) => (
            <span key={s.key} style={{ height: `${(r[s.key] / scale.top) * 100}%`, background: s.color }} />
          ))}
        </span>
      )}
    </Plot>
  );
}

export function LineChart({ rows, series, format, tip }) {
  const max = Math.max(1, ...rows.flatMap((r) => series.map((s) => r[s.key] ?? 0)));
  const scale = secondsScale(max);
  const x = (i) => ((i + 0.5) / rows.length) * 100;
  const y = (v) => 100 - (v / scale.top) * 100;
  return (
    <Plot
      rows={rows} scale={scale} format={format} tip={tip} line
      behind={
        <svg className="an-lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {series.map((s) => (
            <path key={s.key} d={linePath(rows, s.key, x, y)} style={{ stroke: s.color }} />
          ))}
        </svg>
      }
    >
      {(r, i, active) => {
        // A dot on the hovered point, and on a point with no neighbour (a line needs two points).
        const alone = (key) => rows[i - 1]?.[key] == null && rows[i + 1]?.[key] == null;
        return series.filter((s) => r[s.key] != null && (active || alone(s.key))).map((s) => (
          <span key={s.key} className="an-dot" style={{ top: `${y(r[s.key])}%`, background: s.color }} />
        ));
      }}
    </Plot>
  );
}

function linePath(rows, key, x, y) {
  let pen = "M";
  return rows.map((r, i) => {
    if (r[key] == null) {
      pen = "M";
      return "";
    }
    const point = `${pen}${x(i).toFixed(2)},${y(r[key]).toFixed(2)}`;
    pen = "L";
    return point;
  }).join("");
}

// Axes, grid, and one hover / focus target per row.
function Plot({ rows, scale, format, tip, behind, line, labels = 7, children }) {
  const [active, setActive] = useState(null);
  const every = Math.ceil(rows.length / labels);
  const columns = { gridTemplateColumns: `repeat(${rows.length}, minmax(0, 1fr))` };
  return (
    <div className="an-plot">
      <div className="an-y num" aria-hidden="true">
        {scale.ticks.map((v) => <span key={v} style={{ bottom: `${(v / scale.top) * 100}%` }}>{format(v)}</span>)}
        <b>{format(scale.top)}</b>
      </div>
      <div className="an-area">
        {scale.ticks.map((v) => <span key={v} className="an-grid" style={{ bottom: `${(v / scale.top) * 100}%` }} />)}
        {behind}
        <ol className="an-cols" style={columns}>
          {rows.map((r, i) => (
            <li
              key={r.key}
              className={line ? "an-col an-col-line" : "an-col"}
              tabIndex={0}
              aria-label={`${r.name}: ${tip(r).map((t) => `${t.label} ${t.value}`).join(", ")}`}
              onMouseEnter={() => setActive(i)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
            >
              {children(r, i, active === i)}
              {active === i && (
                <span className={`an-tip ${i >= rows.length / 2 ? "an-tip-left" : ""}`} style={{ "--i": i, "--n": rows.length }} aria-hidden="true">
                  <strong>{r.name}</strong>
                  {tip(r).map((t) => (
                    <span key={t.label}>
                      <i style={{ background: t.color || "transparent" }} />{t.label}<b className="num">{t.value}</b>
                    </span>
                  ))}
                </span>
              )}
            </li>
          ))}
        </ol>
      </div>
      <ol className="an-x num" aria-hidden="true" style={columns}>
        {rows.map((r, i) => <li key={r.key}>{i % every === 0 && <span>{r.label}</span>}</li>)}
      </ol>
    </div>
  );
}

export function BarList({ rows, total }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="an-bars">
      {rows.map((r) => (
        <li key={r.key}>
          <span className="an-bar-name">{r.name}</span>
          <span className="an-bar-value num">{r.value}<small>{share(r.value, total)}</small></span>
          <span className="an-bar-track" aria-hidden="true">
            {r.value > 0 && <span style={{ width: `${(r.value / max) * 100}%`, background: r.color }} />}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function share(part, whole) {
  if (!whole) return "–";
  const p = (part / whole) * 100;
  return `${p > 0 && p < 10 ? p.toFixed(1).replace(/\.0$/, "") : Math.round(p)}%`;
}

function ticksOf(top, step) {
  return Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
}
// About four steps of 1, 2 or 5 x 10^n, never less than one question.
function wholeScale(max) {
  const step = Math.max(1, niceStep(max));
  const top = Math.ceil(max / step) * step;
  return { top, ticks: ticksOf(top, step) };
}
// The same, in whole or half seconds, for values in milliseconds.
function secondsScale(max) {
  const step = Math.max(0.5, niceStep(max / 1000)) * 1000;
  const top = Math.ceil(max / step) * step;
  return { top, ticks: ticksOf(top, step) };
}
function niceStep(max) {
  const raw = max / 4;
  const pow = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 5, 10].map((m) => m * pow).find((s) => s >= raw * 0.999);
}
