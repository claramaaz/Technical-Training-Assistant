import { useEffect, useState } from "react";
import { api, download } from "../api.js";
import { toast } from "../toast.js";
import Skeleton from "../Skeleton.jsx";
import { BarList, ChartPanel, ColumnChart, LineChart, share } from "./charts.jsx";
import "./analytics.css";

// Analytics page (P7-43; FR-007, UC-09, FR-010). Reads GET /admin/analytics?from=&to=.
//   1. The admin picks a period (UC-09 step 1). Days and hours are UTC, as in the query log.
//   2. One row of numbers, each compared with the period of the same length just before:
//      questions, answered, no answer, failure rate (FR-007), latency, good ratings (FR-010) (step 2).
//   3. Six charts side by side on a wide screen: outcomes, latency, ratings over time (per day, or per
//      hour when the period is one day), hours of the day, spread of the latency, kinds of answer.
//   4. The questions to review, in three tabs: no answer, failed, rated bad (step 3).
//   A1: no question in the period -> an empty state.
const PRESETS = [
  { key: "today", label: "Today", days: 1 },
  { key: "7", label: "7 days", days: 7 },
  { key: "30", label: "30 days", days: 30 },
  { key: "90", label: "90 days", days: 90 },
];

// Colours follow the meaning everywhere on the page (analytics.css).
const OUTCOMES = [
  { key: "answered", label: "Answered", color: "var(--c-1)" },
  { key: "low_confidence", label: "Low confidence", color: "var(--c-2)" },
  { key: "no_answer", label: "No answer", color: "var(--c-3)" },
  { key: "errors", label: "Failed", color: "var(--c-4)" },
];
const SPEEDS = [
  { key: "p50_ms", label: "Median", color: "var(--c-1)" },
  { key: "p95_ms", label: "95% are under", color: "var(--c-3)" },
];
const RATINGS = [
  { key: "good", label: "Good", color: "var(--c-1)" },
  { key: "bad", label: "Bad", color: "var(--c-4)" },
];
const ONE = [{ key: "questions", label: "Questions", color: "var(--c-1)" }];
const MODES = [
  { key: "llm", name: "Written answer" },
  { key: "extractive", name: "Quoted passages" },
  { key: "chat", name: "Conversation" },
  { key: "document", name: "Document made" },
  { key: "no_answer", name: "No answer" },
  { key: "none", name: "Figures only or failed" },
];

function utcDay(offset = 0) {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
}

export default function Analytics({ page, onSessionExpired }) {
  const [preset, setPreset] = useState("7");
  const [custom, setCustom] = useState({ from: utcDay(-6), to: utcDay() });
  const [state, setState] = useState({ status: "loading" });

  const period = (() => {
    const p = PRESETS.find((x) => x.key === preset);
    return p ? { from: utcDay(-(p.days - 1)), to: utcDay() } : custom;
  })();

  useEffect(() => {
    const controller = new AbortController();
    setState((s) => ({ ...s, status: "loading" }));
    api(`/admin/analytics?from=${period.from}&to=${period.to}`, { signal: controller.signal, onSessionExpired })
      .then((data) => setState({ status: "ready", data }))
      .catch((e) => {
        if (e.name !== "AbortError" && e.status !== 401) setState({ status: "error", error: e.message });
      });
    return () => controller.abort();
  }, [period.from, period.to, onSessionExpired]);

  const data = state.data;
  return (
    <section className="admin-page dash-page">
      <header className="dash-head">
        <div>
          <h1>{page.title}</h1>
          <p>{formatDay(period.from)}{period.from !== period.to && ` to ${formatDay(period.to)}`} (UTC)</p>
        </div>
        <div className="an-period" role="group" aria-label="Period">
          {preset === "custom" && (
            <div className="an-custom">
              <input type="date" aria-label="From" value={custom.from} max={custom.to} onChange={(e) => e.target.value && setCustom({ ...custom, from: e.target.value })} />
              <span aria-hidden="true">to</span>
              <input type="date" aria-label="To" value={custom.to} min={custom.from} max={utcDay()} onChange={(e) => e.target.value && setCustom({ ...custom, to: e.target.value })} />
            </div>
          )}
          <div className="segmented an-presets">
            {[...PRESETS, { key: "custom", label: "Custom" }].map((p) => (
              <button key={p.key} type="button" aria-pressed={preset === p.key} onClick={() => setPreset(p.key)}>{p.label}</button>
            ))}
          </div>
          <button type="button" className="btn btn-quiet btn-small" disabled={!data?.totals.questions} onClick={() =>
            download(`/admin/reports/usage?from=${period.from}&to=${period.to}`, { onSessionExpired })
              .catch((e) => e.status !== 401 && toast(e.message, { kind: "error", id: "document" }))}>
            Download Excel
          </button>
        </div>
      </header>

      {state.status === "error" && <p className="notice notice-error" role="alert">{state.error}</p>}
      {state.status === "loading" && !data && <Skeleton kind="dashboard" label="Loading the numbers…" />}

      {data && (
        <div className={state.status === "loading" ? "stale" : undefined} aria-busy={state.status === "loading"}>
          {data.totals.questions === 0 ? (
            <div className="admin-empty" role="status">
              <strong>No question was asked in this period.</strong> Choose a longer period, or come back once
              learners have used the chat.
            </div>
          ) : (
            <>
              <Numbers data={data} />
              <Charts data={data} />
              <Review data={data} />
            </>
          )}
        </div>
      )}
    </section>
  );
}

function Numbers({ data }) {
  const t = data.totals;
  const before = data.previous;
  const known = before.totals.questions > 0;
  const rated = data.ratings.good + data.ratings.bad;
  const ratedBefore = before.ratings.good + before.ratings.bad;
  const answered = (x) => (x.totals.answered + x.totals.low_confidence) / x.totals.questions;
  const points = (now, then) => (known ? { diff: Math.round((now - then) * 100), unit: " pts" } : null);

  return (
    <dl className="dash-numbers stagger">
      <Stat label="Questions" value={t.questions} change={known ? { diff: t.questions - before.totals.questions, unit: "" } : null} />
      <Stat label="Answered" value={share(t.answered + t.low_confidence, t.questions)} change={points(answered(data), answered(before))} better="up" />
      <Stat label="No answer" value={share(t.no_answer, t.questions)} change={points(data.no_answer_rate, before.no_answer_rate)} better="down" />
      <Stat label="Failure rate" value={share(t.error, t.questions)} change={points(data.failure_rate, before.failure_rate)} better="down" />
      <Stat
        label="Median time" value={seconds(data.latency_ms.p50)} better="down"
        change={data.latency_ms.p50 !== null && before.latency_ms.p50 !== null
          ? { diff: Math.round((data.latency_ms.p50 - before.latency_ms.p50) / 100) / 10, unit: " s" } : null}
      />
      <Stat
        label="Rated good" value={rated ? share(data.ratings.good, rated) : "–"} better="up"
        change={rated && ratedBefore ? points(data.ratings.good / rated, before.ratings.good / ratedBefore) : null}
        note={rated ? `${rated} rating${rated === 1 ? "" : "s"}` : "No ratings yet"}
      />
    </dl>
  );
}

// change: the difference with the period before. The words say it, the colour only helps.
function Stat({ label, value, change, better, note }) {
  let text = note || "No earlier data";
  let tone = "";
  if (change) {
    const { diff, unit } = change;
    text = diff === 0 ? "Same as before" : `${diff > 0 ? "▲" : "▼"} ${Math.abs(diff)}${unit === " pts" && Math.abs(diff) === 1 ? " pt" : unit} vs before`;
    if (diff !== 0 && better) tone = (diff > 0) === (better === "up") ? "dash-better" : "dash-worse";
  }
  return (
    <div className="dash-number" title="Compared with the period of the same length just before">
      <dt>{label}</dt>
      <dd className="dash-value">{value}</dd>
      <dd className={`dash-change ${tone}`}>{text}</dd>
    </div>
  );
}

function Charts({ data }) {
  const oneDay = data.per_day.length === 1;
  const hours = data.by_hour.map((r) => ({
    ...r, key: r.hour, label: `${String(r.hour).padStart(2, "0")}h`, name: `${String(r.hour).padStart(2, "0")}:00 UTC`,
  }));
  const time = oneDay ? hours : data.per_day.map((r) => ({ ...r, key: r.day, label: shortDay(r.day), name: formatDay(r.day) }));
  const per = oneDay ? "per hour" : "per day";
  const first = { label: oneDay ? "Hour" : "Day", value: (r) => r.name };
  const column = (s, format = (v) => v) => ({ label: s.label, value: (r) => format(r[s.key]) });
  const lines = (series, format = (v) => v) => (r) => series.map((s) => ({ label: s.label, value: format(r[s.key]), color: s.color }));
  const total = { label: "Questions", value: (r) => r.questions };

  const buckets = data.latency_buckets.map((b, i, all) => {
    const from = i ? all[i - 1].up_to_ms / 1000 : 0;
    const to = b.up_to_ms && b.up_to_ms / 1000;
    return {
      ...b, key: i, label: to ? `${from}–${to}` : `${from}+`, name: to ? `${from} to ${to} seconds` : `${from} seconds or more`,
    };
  });
  const modes = MODES.map((m) => ({ ...m, value: data.by_mode[m.key] || 0, color: "var(--c-1)" })).filter((m) => m.value > 0)
    .sort((a, b) => b.value - a.value);
  const rated = data.ratings.good + data.ratings.bad;
  const questions = data.totals.questions;

  return (
    <div className={`an-grid-page ${oneDay ? "an-one-day" : ""}`}>
      <ChartPanel title={`Questions ${per}`} className="an-half" series={OUTCOMES} rows={time} columns={[first, total, ...OUTCOMES.map((s) => column(s))]}>
        <ColumnChart rows={time} series={OUTCOMES} tip={(r) => [...lines(OUTCOMES)(r), { label: "Total", value: r.questions }]} />
      </ChartPanel>
      <ChartPanel title={`Response time ${per}`} className="an-half" series={SPEEDS} rows={time} columns={[first, ...SPEEDS.map((s) => column(s, seconds))]}>
        <LineChart rows={time} series={SPEEDS} format={(v) => `${v / 1000} s`} tip={lines(SPEEDS, seconds)} />
      </ChartPanel>
      {!oneDay && (
        <ChartPanel title="Busiest hours" note="UTC, all days together" rows={hours} columns={[{ label: "Hour", value: (r) => r.name }, total]}>
          <ColumnChart rows={hours} series={ONE} labels={6} tip={lines(ONE)} />
        </ChartPanel>
      )}
      <ChartPanel title="How long answers take" note="Seconds, failed questions left out" rows={buckets} columns={[{ label: "Time", value: (r) => r.name }, total]}>
        <ColumnChart rows={buckets} series={ONE} tip={lines(ONE)} />
      </ChartPanel>
      <ChartPanel
        title={`Ratings ${per}`} series={RATINGS} rows={time} columns={[first, ...RATINGS.map((s) => column(s))]}
        empty={rated ? null : "No answer of this period was rated. Learners rate an answer with the Good and Bad buttons under it."}
      >
        <ColumnChart rows={time} series={RATINGS} labels={4} tip={lines(RATINGS)} />
      </ChartPanel>
      <ChartPanel title="Kinds of answer" rows={modes} columns={[{ label: "Answer", value: (r) => r.name }, { label: "Questions", value: (r) => r.value }, { label: "Share", value: (r) => share(r.value, questions) }]}>
        <BarList rows={modes} total={questions} />
      </ChartPanel>
    </div>
  );
}

function Review({ data }) {
  const tabs = [
    { key: "no_answer", label: "No answer", total: data.totals.no_answer, rows: data.unanswered, empty: "Every question in this period found an answer." },
    { key: "failed", label: "Failed", total: data.totals.error, rows: data.failed, empty: "No question ended in an error in this period." },
    { key: "bad", label: "Rated bad", total: data.ratings.bad, rows: data.bad_responses, empty: "No answer of this period was rated bad." },
  ];
  const [chosen, setChosen] = useState(null);
  // Until the admin chooses, the first list that has something in it.
  const tab = tabs.find((t) => t.key === chosen) || tabs.find((t) => t.total > 0) || tabs[0];
  return (
    <section className="dash-panel an-review">
      <div className="dash-panel-head">
        <h2>Questions to review</h2>
        <div className="segmented an-tabs" role="group" aria-label="List">
          {tabs.map((t) => (
            <button key={t.key} type="button" aria-pressed={t === tab} onClick={() => setChosen(t.key)}>
              {t.label} <span className="num">{t.total}</span>
            </button>
          ))}
        </div>
      </div>
      {tab.rows.length === 0 ? (
        <p className="an-none">{tab.empty}</p>
      ) : (
        <ul className="qlist an-list" key={tab.key} tabIndex={0} aria-label={tab.label}>
          {tab.rows.map((q) => (tab.key === "bad" ? <BadAnswer key={`${q.query_id}-${q.rated_by}`} r={q} /> : <Question key={q.id} q={q} />))}
        </ul>
      )}
      {tab.total > tab.rows.length && <p className="muted">Only the most recent {tab.rows.length} of {tab.total} are listed.</p>}
    </section>
  );
}

function Question({ q }) {
  return (
    <li>
      <details>
        <summary>
          <span className="q-text">{q.query}</span>
          <span className="q-time">{formatTime(q.asked_at)}</span>
        </summary>
        <dl className="q-detail">
          {q.rewritten_query && <><dt>Searched as</dt><dd>{q.rewritten_query}</dd></>}
          <dt>Page</dt><dd>{q.endpoint === "chat" ? "Chat" : `/${q.endpoint}`}</dd>
          <dt>Best match score</dt><dd className="num">{q.top_score ?? "nothing returned"}</dd>
          <dt>Figures returned</dt><dd className="num">{q.result_count}</dd>
          <dt>Answer</dt><dd>{answerMode(q.answer_mode)}</dd>
          <dt>Time taken</dt><dd className="num">{seconds(q.latency_ms)}</dd>
          {q.error && <><dt>Error</dt><dd><code>{q.error}</code></dd></>}
        </dl>
      </details>
    </li>
  );
}

function BadAnswer({ r }) {
  return (
    <li className="q-row">
      <span className="q-text">{r.query}</span>
      <span className="q-meta">
        {r.rewritten_query && <>searched as “{r.rewritten_query}”, </>}
        {answerMode(r.answer_mode).toLowerCase()}, rated by {r.rated_by} on {formatTime(r.rated_at)}
      </span>
    </li>
  );
}

function answerMode(mode) {
  return { llm: "Written answer", extractive: "Quoted passages (no summary)", no_answer: "No answer", chat: "Conversation", document: "Document made" }[mode] || "Figures only";
}
function seconds(ms) {
  if (ms === null || ms === undefined) return "–";
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}
function formatDay(day) {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, { timeZone: "UTC", weekday: "short", month: "short", day: "numeric" });
}
function shortDay(day) {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, { timeZone: "UTC", month: "short", day: "numeric" });
}
function formatTime(value) {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
