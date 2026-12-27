import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { toast } from "../toast.js";
import { navigate } from "../useHashRoute.js";
import AssistantTurn, { NO_ANSWER } from "./AssistantTurn.jsx";
import SourceDialog from "./SourceDialog.jsx";
import "./chat.css";

const MAX_LENGTH = 500;         // same limit as the server (POST /chat)
const COUNT_FROM = 400;         // from here the number of characters left is shown
const HISTORY_TURNS = 3;        // the server keeps the last 3 questions and answers (chat.py)
const EXAMPLES = [
  "What are the four forces acting on an airplane in flight?",
  "How does the pitot-static system work?",
  "What causes carburetor icing?",
];

// The learner page (P7-56; FR-009, UC-02): a cumulative chat, like the middle column of NotebookLM.
// Every message is sent with the conversation so far, so a follow-up such as "and if it is blocked?"
// is understood (the server rewrites it into a standalone question before searching).
//
// visible: false while an Admin looks at another page. The chat stays mounted, so the conversation
// is kept, a running question goes on, and its answer is announced in a toast.
export default function ChatPage({ visible = true, onSessionExpired }) {
  const [turns, setTurns] = useState([]); // { id, message, status: loading | done | stopped | error, data?, error? }
  const [draft, setDraft] = useState("");
  const [empty, setEmpty] = useState(false);
  const [source, setSource] = useState(null); // { result, query } shown in the View source window
  const busy = turns.some((t) => t.status === "loading");
  const [settled, setSettled] = useState(() => new Set()); // answers already seen: not animated again
  const lastTurnRef = useRef(null);
  const requestRef = useRef(null); // AbortController of the running question
  const scrollRef = useRef(0);     // where the conversation was when the page was left
  const visibleRef = useRef(visible);
  const inputRef = useRef(null);
  const nextId = useRef(1);

  // A new question moves to the top of the screen and its answer fills the space below, so the
  // answer is read from its first line (the page does not move again when the answer arrives).
  useEffect(() => {
    if (turns.length === 0) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    lastTurnRef.current?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
  }, [turns.length]);

  useLayoutEffect(() => {
    visibleRef.current = visible;
    if (!visible) {
      setSettled(new Set(turns.filter((t) => t.status !== "loading").map((t) => t.id)));
      return undefined;
    }
    window.scrollTo(0, scrollRef.current);
    const onScroll = () => { scrollRef.current = window.scrollY; };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [visible]);

  useEffect(() => {
    // With a mouse and keyboard, start typing at once. Not on a phone: the keyboard would open.
    if (visible && window.matchMedia("(pointer: fine)").matches) inputRef.current?.focus({ preventScroll: true });
  }, [visible]);

  useEffect(() => () => requestRef.current?.abort(), []); // logged out: drop the running question

  // The conversation sent to the server: the learner's questions and the answers as plain text.
  function historyBefore(list) {
    return list
      .filter((t) => t.status === "done")
      .slice(-HISTORY_TURNS)
      .flatMap((t) => [
        { role: "user", content: t.message },
        { role: "assistant", content: answerText(t.data) },
      ]);
  }

  async function ask(text) {
    const message = text.trim();
    if (!message) return setEmpty(true); // UC-02 A2
    if (busy) return;
    setEmpty(false);
    const id = nextId.current++;
    const earlier = turns;
    setTurns([...earlier, { id, message, status: "loading" }]);
    setDraft("");
    const request = new AbortController();
    requestRef.current = request;
    try {
      const data = await api("/chat", {
        method: "POST",
        json: { message, history: historyBefore(earlier), k: 5 },
        signal: request.signal,
        quiet: true, // the turn shows its own loading state
        onSessionExpired,
      });
      setTurns((list) => list.map((t) => (t.id === id ? { ...t, status: "done", data } : t)));
      announce("Your answer is ready.", "good");
    } catch (error) {
      if (error.status === 401) return;
      if (error.name === "AbortError") {
        setTurns((list) => list.map((t) => (t.id === id ? { ...t, status: "stopped" } : t)));
        return;
      }
      setTurns((list) => list.map((t) => (t.id === id ? { ...t, status: "error", error: error.message } : t)));
      announce("Your question could not be answered.", "error");
    }
    if (visibleRef.current) inputRef.current?.focus({ preventScroll: true });
  }

  function announce(text, kind) {
    if (visibleRef.current) return;
    toast(text, { kind, id: "chat", duration: 0, action: { label: "Open the chat", onClick: () => navigate("/chat") } });
  }

  function newChat() {
    requestRef.current?.abort();
    setTurns([]);
    setDraft("");
    setEmpty(false);
    inputRef.current?.focus({ preventScroll: true });
  }

  function onKeyDown(event) {
    // Enter sends, Shift+Enter makes a new line (as in most chats).
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      ask(draft);
    }
  }

  return (
    <div className={`chat ${turns.length === 0 ? "chat-new" : ""}`}>
      <div className="chat-scroll">
        {turns.length === 0 ? (
          <section className="chat-welcome">
            <h1>What would you like to understand?</h1>
            <p>
              Ask about a topic or a symptom. You get an explanation from the FAA handbooks with the figure
              and the page it comes from.
            </p>
            <ul className="examples stagger">
              {EXAMPLES.map((q) => (
                <li key={q}>
                  <button type="button" className="follow-up" onClick={() => ask(q)}>
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ) : (
          <ol className="turns" aria-live="polite">
            {turns.map((t, i) => (
              <li
                key={t.id}
                ref={i === turns.length - 1 ? lastTurnRef : undefined}
                className={`turn ${settled.has(t.id) ? "turn-settled" : ""}`}
              >
                <p className="turn-user">{t.message}</p>
                <AssistantTurn
                  turn={t}
                  busy={busy}
                  onAsk={ask}
                  onRetry={() => ask(t.message)}
                  onOpenSource={(result) => setSource({ result, query: t.message })}
                  onSessionExpired={onSessionExpired}
                />
              </li>
            ))}
          </ol>
        )}
      </div>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          ask(draft);
        }}
      >
        {empty && <p className="composer-hint" role="alert">Please type a question.</p>}
        <div className="composer-box">
          <label htmlFor="chat-input" className="visually-hidden">Your question</label>
          <textarea
            id="chat-input"
            ref={inputRef}
            rows={1}
            maxLength={MAX_LENGTH}
            value={draft}
            placeholder={turns.length ? "Ask a follow-up question" : "Ask a question about the handbooks"}
            onChange={(e) => {
              setDraft(e.target.value);
              if (empty) setEmpty(false);
            }}
            onKeyDown={onKeyDown}
            enterKeyHint="send"
          />
          {draft.length >= COUNT_FROM && (
            <span className="composer-count num">{MAX_LENGTH - draft.length} left</span>
          )}
          {busy ? (
            <button key="stop" type="button" className="send send-stop" onClick={() => requestRef.current?.abort()} aria-label="Stop" title="Stop">
              <span className="stop-square" aria-hidden="true" />
            </button>
          ) : (
          <button key="send" type="submit" className={`send ${draft.trim() ? "send-ready" : ""}`} aria-label="Send" title="Send">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
              strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 19V5M5 12l7-7 7 7" />
            </svg>
          </button>
          )}
        </div>
        <div className="composer-foot">
          <p>Training use only. Answers are not operational aviation guidance.</p>
          {turns.length > 0 && <button type="button" className="btn-text" onClick={newChat}>New chat</button>}
        </div>
      </form>

      <SourceDialog
        result={source?.result}
        query={source?.query}
        onClose={() => setSource(null)}
        onSessionExpired={onSessionExpired}
      />
    </div>
  );
}

function answerText(data) {
  if (data?.answer?.mode === "chat") return data.answer.sentences.map((s) => s.text).join(" ");
  if (!data || data.answer?.mode === "no_answer" || !data.results?.length) return data?.no_answer?.text || NO_ANSWER;
  return (data.answer?.sentences || []).map((s) => s.text).join(" ");
}
