import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { toast } from "../toast.js";
import Skeleton from "../Skeleton.jsx";
import { navigate } from "../useHashRoute.js";
import AssistantTurn, { NO_ANSWER } from "./AssistantTurn.jsx";
import ChatHistory from "./ChatHistory.jsx";
import SourceDialog from "./SourceDialog.jsx";
import "./chat.css";

const MAX_LENGTH = 500;         // same limit as the server (POST /chat)
const COUNT_FROM = 400;         // from here the number of characters left is shown
// A mouse and keyboard. On a phone, focusing the question box would open the keyboard over the answer.
const typing = () => window.matchMedia("(pointer: fine)").matches;
const HISTORY_TURNS = 3;        // the server keeps the last 3 questions and answers (chat.py)
const EXAMPLES = [
  "What are the four forces acting on an airplane in flight?",
  "How does the pitot-static system work?",
  "What causes carburetor icing?",
  "Make me a quiz on wing flaps",
];

// The learner page (P7-56; FR-009, UC-02): a cumulative chat, like the middle column of NotebookLM.
// Every message is sent with the conversation so far, so a follow-up such as "and if it is blocked?"
// is understood (the server rewrites it into a standalone question before searching).
// Every chat is saved on the server (ChatHistory.jsx lists them) and can be reopened and continued.
// Changing chat does not stop a running question: its answer is saved, and announced in a toast.
//
// visible: false while the user looks at another page. The chat stays mounted, so a running question
// goes on and its answer is announced in a toast. Loading the page or coming back to it opens a NEW
// chat, unless a question is still running or the toast was used; the earlier chats are in the list.
//
// actions: the place in the header for the buttons of the chat on a small screen (TopNav.jsx).
export default function ChatPage({ visible = true, actions, onSessionExpired }) {
  const [turns, setTurns] = useState([]); // { id, message, status: loading | done | stopped | error, data?, error? }
  const [draft, setDraft] = useState("");
  const [empty, setEmpty] = useState(false);
  const [source, setSource] = useState(null); // { result, query } shown in the View source window
  const busy = turns.some((t) => t.status === "loading");
  const [settled, setSettled] = useState(() => new Set()); // answers already seen: not animated again
  const lastTurnRef = useRef(null);
  const requests = useRef(new Map()); // turn id -> AbortController of the running questions
  const [chats, setChats] = useState(null); // see ChatHistory
  const [chatId, setChatId] = useState(null); // null = a new chat, not saved before its first question
  const chatIdRef = useRef(null); // the same, for an answer that arrives later
  const [opening, setOpening] = useState(false);
  const scrollRef = useRef(0);     // where the conversation was when the page was left
  const visibleRef = useRef(visible);
  const keepChat = useRef(false);  // the user comes back through the toast, to one given chat
  const inputRef = useRef(null);
  const nextId = useRef(1);
  const reopened = useRef(false); // the turns that arrive next are those of a saved chat

  // A new question moves to the top of the screen and its answer fills the space below, so the
  // answer is read from its first line (the page does not move again when the answer arrives).
  useEffect(() => {
    if (turns.length === 0) return undefined;
    if (reopened.current) {
      reopened.current = false;
      return holdAtTop(lastTurnRef.current);
    }
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    lastTurnRef.current?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
    return undefined;
  }, [turns.length]);

  useLayoutEffect(() => {
    const cameBack = visible && !visibleRef.current;
    visibleRef.current = visible;
    if (cameBack && !keepChat.current && !busy) {
      startNewChat();
      scrollRef.current = 0;
    }
    keepChat.current = false;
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
    if (visible && typing()) inputRef.current?.focus({ preventScroll: true });
  }, [visible]);

  useEffect(() => () => requests.current.forEach((r) => r.abort()), []); // logged out: drop the running questions

  const loadChats = useCallback(async () => {
    try {
      setChats((await api("/chats", { quiet: true, onSessionExpired })).chats);
    } catch {
      setChats((list) => (Array.isArray(list) ? list : "error"));
    }
  }, [onSessionExpired]);

  useEffect(() => {
    loadChats();
  }, []);

  function setCurrent(id) {
    chatIdRef.current = id;
    setChatId(id);
  }

  async function openChat(id) {
    if (id === chatIdRef.current && turns.length > 0) return;
    setCurrent(id);
    setTurns([]);
    setEmpty(false);
    setOpening(true);
    try {
      const chat = await api(`/chats/${id}`, { quiet: true, onSessionExpired });
      if (chatIdRef.current !== id) return; // another chat was opened meanwhile
      const loaded = chat.turns.map((t) => ({ id: nextId.current++, message: t.message, status: "done", data: t.data }));
      setSettled((seen) => new Set([...seen, ...loaded.map((t) => t.id)]));
      reopened.current = loaded.length > 0;
      setTurns((list) => [...loaded, ...list.filter((t) => !loaded.some((l) => sameAnswer(l, t)))]);
    } catch (error) {
      if (chatIdRef.current !== id || error.status === 401) return;
      setCurrent(null);
      toast(error.message, { kind: "error", id: "chat" });
      loadChats();
    } finally {
      if (chatIdRef.current === id || chatIdRef.current === null) setOpening(false);
    }
  }

  async function deleteChat(id) {
    try {
      await api(`/chats/${id}`, { method: "DELETE", onSessionExpired });
      setChats((list) => (Array.isArray(list) ? list.filter((c) => c.id !== id) : list));
      if (chatIdRef.current === id) newChat();
    } catch (error) {
      if (error.status !== 401) toast(error.message, { kind: "error", id: "chat" });
      loadChats();
    }
  }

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
    if (busy || opening) return;
    setEmpty(false);
    const id = nextId.current++;
    const chat = chatIdRef.current ?? crypto.randomUUID();
    if (!chatIdRef.current) setCurrent(chat);
    const earlier = turns;
    setTurns([...earlier, { id, message, status: "loading" }]);
    setDraft("");
    if (!typing()) inputRef.current?.blur(); // closes the keyboard, which would cover the answer
    const request = new AbortController();
    requests.current.set(id, request);
    try {
      const data = await api("/chat", {
        method: "POST",
        json: { message, history: historyBefore(earlier), k: 5, conversation_id: chat },
        signal: request.signal,
        quiet: true, // the turn shows its own loading state
        onSessionExpired,
      });
      const done = { id, message, status: "done", data };
      if (chatIdRef.current === chat) {
        setTurns((list) => {
          if (list.some((t) => t.id === id)) return list.map((t) => (t.id === id ? done : t));
          // The chat was left and reopened meanwhile: add the answer, unless it was loaded with the chat.
          return list.some((t) => sameAnswer(t, done)) ? list : [...list, done];
        });
      }
      loadChats();
      announce("Your answer is ready.", "good", chat);
    } catch (error) {
      if (error.status === 401) return;
      if (error.name === "AbortError") {
        setTurns((list) => list.map((t) => (t.id === id ? { ...t, status: "stopped" } : t)));
        return;
      }
      setTurns((list) => list.map((t) => (t.id === id ? { ...t, status: "error", error: error.message } : t)));
      announce("Your question could not be answered.", "error", chat);
    } finally {
      requests.current.delete(id);
    }
    if (typing() && visibleRef.current && chatIdRef.current === chat) inputRef.current?.focus({ preventScroll: true });
  }

  // Only when the user is looking at another page or another chat.
  function announce(text, kind, chat) {
    if (visibleRef.current && chatIdRef.current === chat) return;
    const show = () => { keepChat.current = !visibleRef.current; navigate("/chat"); openRef.current(chat); };
    toast(text, { kind, id: "chat", duration: 0, action: { label: "Open the chat", onClick: show } });
  }

  function startNewChat() {        // keeps what was typed and not sent
    setCurrent(null);
    setOpening(false);
    setTurns([]);
    setEmpty(false);
  }

  function newChat() {
    startNewChat();
    setDraft("");
    if (typing()) inputRef.current?.focus({ preventScroll: true });
  }

  const openRef = useRef(openChat); // for a toast shown long ago: always the latest function
  openRef.current = openChat;

  function onKeyDown(event) {
    // Enter sends, Shift+Enter makes a new line (as in most chats).
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      ask(draft);
    }
  }

  return (
    <div className="chat-layout">
    <ChatHistory actions={visible ? actions : null} chats={chats} currentId={chatId} onOpen={openChat} onNew={newChat} onDelete={deleteChat} onRetry={loadChats} />
    <div className={`chat ${turns.length === 0 && !opening ? "chat-new" : ""}`}>
      <div className="chat-scroll">
        {opening && turns.length === 0 ? (
          <Skeleton kind="answer" label="Opening the chat…" />
        ) : turns.length === 0 ? (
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
            placeholder={turns.length ? "Ask a follow-up question" : "Ask about the handbooks"}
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
            <button key="stop" type="button" className="send send-stop" onClick={() => turns.forEach((t) => requests.current.get(t.id)?.abort())} aria-label="Stop" title="Stop">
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
        </div>
      </form>

      <SourceDialog
        result={source?.result}
        query={source?.query}
        onClose={() => setSource(null)}
        onSessionExpired={onSessionExpired}
      />
    </div>
    </div>
  );
}

// A reopened chat starts at its last question. The figures above it change the page height while they
// load, so the place is kept until they are there or the user scrolls. Returns the function that stops it.
const HOLD_MS = 4000;
function holdAtTop(turn) {
  const place = () => turn.scrollIntoView({ behavior: "auto", block: "start" });
  const observer = new ResizeObserver(place);
  const events = ["wheel", "touchstart", "pointerdown", "keydown"];
  const stop = () => {
    observer.disconnect();
    clearTimeout(timer);
    events.forEach((e) => window.removeEventListener(e, stop));
  };
  const timer = setTimeout(stop, HOLD_MS);
  events.forEach((e) => window.addEventListener(e, stop, { passive: true }));
  place();
  observer.observe(turn.parentElement);
  return stop;
}

function sameAnswer(a, b) {
  return Boolean(a.data?.query_id) && a.data.query_id === b.data?.query_id;
}

function answerText(data) {
  if (data?.answer?.mode === "chat") return data.answer.sentences.map((s) => s.text).join(" ");
  if (!data || data.answer?.mode === "no_answer" || !data.answer?.sentences?.length) return data?.no_answer?.text || NO_ANSWER;
  return (data.answer?.sentences || []).map((s) => s.text).join(" ");
}
