import { useEffect, useState } from "react";
import LazyImage from "../LazyImage.jsx";
import { LogoMark } from "../Logo.jsx";
import AnswerText from "./AnswerText.jsx";
import { Caption } from "./caption.jsx";
import FigurePlate, { TextPlate } from "./FigurePlate.jsx";
import DocumentCard from "../documents/DocumentCard.jsx";
import Rating from "./Rating.jsx";
import Skeleton from "../Skeleton.jsx";

export const NO_ANSWER = "No adequate answer was found in the handbooks.";
// Why there is no answer (chat.py, guard); the text under it says what to do instead.
const NO_ANSWER_TITLE = {
  question: NO_ANSWER,
  off_topic: "That is outside the FAA handbooks.",
  operational: "I can't decide that for a real flight.",
  manipulation: "I can only help with the FAA handbooks.",
};
// FR-002 / brief section 12: a weak match is shown, but never presented as a sure one.
const LOW_CONFIDENCE = "This answer may not match your question well. Check the source before relying on it.";

// One answer of the assistant (UC-02, FR-009): low-confidence notice, written answer with its
// citations, the main figure in large (the figures cited by the answer come first, chat.py), the
// other returned figures folded away, up to 3 suggested follow-up questions, good / bad buttons.
// A "no answer" shows only the message: no weak figure (FR-002, UC-02 A1).
export default function AssistantTurn({ turn, onOpenSource, onAsk, busy, onRetry, onSessionExpired }) {
  const [othersOpen, setOthersOpen] = useState(false);

  if (turn.status === "loading") {
    return (
      <Assistant>
        <Waiting />
      </Assistant>
    );
  }
  if (turn.status === "stopped") {
    return (
      <Assistant>
        <p className="loading-line" role="status">You stopped this answer.</p>
        <button type="button" className="btn btn-quiet btn-small ask-again" onClick={onRetry} disabled={busy}>
          Ask again
        </button>
      </Assistant>
    );
  }
  if (turn.status === "error") {
    return (
      <Assistant>
        <p className="notice notice-error" role="alert">{turn.error}</p>
        <button type="button" className="btn btn-quiet btn-small ask-again" onClick={onRetry} disabled={busy}>
          Ask again
        </button>
      </Assistant>
    );
  }

  const data = turn.data;
  // Small talk ("hey", "thanks"): a plain reply, with no figure, source or rating (chat.py).
  if (data.answer?.mode === "chat") {
    return (
      <Assistant>
        <AnswerText answer={data.answer} results={[]} onOpenSource={onOpenSource} />
      </Assistant>
    );
  }
  // A file asked for in the chat ("make me a quiz on flaps", backend/documents.py).
  if (data.document) {
    return (
      <Assistant>
        <AnswerText answer={data.answer} results={[]} onOpenSource={onOpenSource} />
        <DocumentCard document={data.document} onSessionExpired={onSessionExpired} />
        <FollowUps title="Ask next" questions={data.follow_ups} onAsk={onAsk} busy={busy} />
      </Assistant>
    );
  }
  if (data.answer?.mode === "no_answer" || !data.answer?.sentences?.length && !data.results?.length) {
    return (
      <Assistant>
        <div className="no-answer" role="alert">
          <strong>{NO_ANSWER_TITLE[data.no_answer?.kind] || NO_ANSWER}</strong>
          <p>{data.no_answer?.text || "Try other words, or ask about a topic covered by the FAA handbooks."}</p>
        </div>
        <FollowUps title="You could ask" questions={data.follow_ups} onAsk={onAsk} busy={busy} />
        <Rating queryId={data.query_id} initial={data.rating} onSessionExpired={onSessionExpired} />
      </Assistant>
    );
  }

  // A reopened chat may have no figure left, if an Admin removed it since (conversations.py).
  // The text sources are shown by the citations; only the first one is a card, when it leads the answer.
  const main = data.results[0];
  const others = data.results.slice(1).filter((r) => r.kind !== "text");
  return (
    <Assistant>
      {data.confidence === "low" && (
        <p className="notice notice-warning" role="alert">
          <strong>Low confidence.</strong> {LOW_CONFIDENCE}
        </p>
      )}
      <AnswerText answer={data.answer} results={data.results} onOpenSource={onOpenSource} />
      {main?.kind === "text" && <TextPlate result={main} onOpenSource={onOpenSource} />}
      {main && main.kind !== "text" && <FigurePlate result={main} query={turn.message} onOpenSource={onOpenSource} onSessionExpired={onSessionExpired} />}

      {others.length > 0 && (
        <div className="others">
          <button type="button" className="others-toggle" aria-expanded={othersOpen} onClick={() => setOthersOpen(!othersOpen)}>
            <span aria-hidden="true">{othersOpen ? "▾" : "▸"}</span> Other figures found ({others.length})
          </button>
          {othersOpen && (
            <ul className="others-list stagger">
              {others.map((r) => (
                <li key={r.id}>
                  <button type="button" className="other" onClick={() => onOpenSource(r)}>
                    <LazyImage src={r.thumbnail_url || r.image_url} alt="" />
                    <span className="other-text">
                      <span className="other-caption"><Caption caption={r.caption} figureNumber={r.figure_id} /></span>
                      <span className="plate-source">{r.handbook}, page {r.printed_page}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <FollowUps title="Ask next" questions={data.follow_ups} onAsk={onAsk} busy={busy} />
      <Rating queryId={data.query_id} initial={data.rating} onSessionExpired={onSessionExpired} />
    </Assistant>
  );
}

function FollowUps({ title, questions, onAsk, busy }) {
  if (!questions?.length) return null;
  return (
    <div className="follow-ups">
      <p className="follow-ups-title">{title}</p>
      <ul>
        {questions.map((q) => (
          <li key={q}>
            <button type="button" className="follow-up" onClick={() => onAsk(q)} disabled={busy}>
              {q}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// The server sends the answer in one piece, so the page cannot say which step it is at: it says what
// is being done, for how long, and shows the shape of the answer.
const LONG_WAIT_S = 12;

function Waiting() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <>
      <p className="loading-line">
        {seconds < LONG_WAIT_S ? "Searching the handbooks and writing the answer…" : "Still working on it. A document can take up to a minute."}{" "}
        <span className="num" aria-hidden="true">{seconds > 1 && `${seconds} s`}</span>
      </p>
      <Skeleton kind="answer" label="The answer is on its way" />
    </>
  );
}

function Assistant({ children }) {
  return (
    <div className="turn-assistant">
      <span className="turn-avatar" aria-hidden="true"><LogoMark size={18} /></span>
      <div className="turn-body">{children}</div>
    </div>
  );
}
