"""Cumulative RAG chat (P7-51, P7-52; supervisor meeting of 13 Nov 2026, docs/SPEC.md FR-009).

chat_turn(message, history, k=5, llm=None, settings=None, retrieve_fn=None)
    -> {"question": str,              # the standalone question that was searched
        "answer": {"mode", "sentences", "fallback_reason"},   # same shape as /answer
        "follow_ups": [str, ...],     # at most 3 suggested next questions
        "results": [...], "reason": None | "no_adequate_answer", "confidence"?: "high" | "low",
        "rewrite_fallback": None | str,
        "excerpts": [...]}           # only with CHAT_TEXT_EXCERPTS=on: the text excerpts that are cited

A greeting, thanks or "who are you" gets a fixed short reply: mode "smalltalk", no results, no search,
no LLM call (backend/chat_style.py). A request such as "more detail" or "in simpler words" searches
the previous topic again and only changes the style of the answer.

One turn of the chat, in 4 steps:
  1. Standalone question. The chat is cumulative: the learner's earlier questions and our answers
     (history) come with every new message. A follow-up such as "and if it is blocked?" cannot be
     searched alone, so the LLM rewrites it with the conversation into "what happens if the pitot
     tube is blocked?". No history -> the message itself, no LLM call. If the rewrite fails, the
     previous question + the message are searched together (rewrite_fallback says why).
  2. Retrieval with that question: same embedding model as at ingestion (backend/retrieval.py).
  3. Answer. The LLM gets the conversation (ONLY to understand the question) and the retrieved
     passages (the ONLY source of facts). The protections of /answer (backend/answer.py) are reused:
     every sentence cited, unknown ids removed, numeric guard (BR-004), refusal on a low-confidence
     match -> no answer (FR-002), extractive answer if the LLM fails.
  4. Up to 3 suggested follow-up questions (empty when there is no LLM answer).
The figures cited by the answer are moved first (cited: true), so the page shows the figure the
explanation is about in large.

Token budget (Groq free tier, 8,000 tokens a minute): the last 10 exchanges are kept, every learner
question in full, old answers cut short, and the answer request is trimmed to MAX_INPUT_TOKENS.

The history is sent by the browser, so it is treated as data: it is JSON-encoded in the user
message, never put in the system prompt, and it is never used as a source of facts.
"""
import json
import logging
from pathlib import Path

from backend import answer as A
from backend import chat_style, embedding, passages, retrieval
from backend.retrieval import NO_ANSWER

PROMPTS = Path(__file__).resolve().parent / "prompts"
REWRITE_PROMPT = PROMPTS / "chat_rewrite_v2.txt"   # v1 kept (EVALUATION 3.9)
ANSWER_PROMPT = PROMPTS / "chat_answer_v6.txt"      # v3, v4, v5 kept (EVALUATION)

MAX_HISTORY_MESSAGES = 20     # the last 10 questions and their answers
MAX_HISTORY_CHARS = 2000      # per message
OLD_ANSWER_CHARS = 80         # what is left of an old answer: enough to know its topic
LAST_ANSWER_CHARS = 300       # the last one: "it" usually points into it
MAX_INPUT_TOKENS = 2800       # answer request, estimated; whole paragraphs need more (backend/passages.py)
# Limits of the chat requests (our choice). MAX_TOKENS includes the model's hidden reasoning.
ANSWER_LIMITS = {"MAX_TOKENS": 900, "TIMEOUT": 25, "REASONING_EFFORT": "low"}
DETAIL_LIMITS = dict(ANSWER_LIMITS, MAX_TOKENS=1400)
REWRITE_LIMITS = {"MAX_TOKENS": 400, "TIMEOUT": 10, "REASONING_EFFORT": "low"}

DEFAULT_STYLE = "3 to 5 sentences."
STYLE_LINES = {
    "detail": "the learner wants more detail: up to 10 sentences, only as far as the passages allow.",
    "summary": "a summary: 2 or 3 sentences.",
    "simple": "simple words a beginner understands, short sentences, 3 to 5 sentences.",
    "steps": 'step by step: one step per sentence, beginning with "First", "Next", "Then"; at most 8.',
    "compare": "a comparison: say what each one is and how they differ, only as the passages state it.",
    "example": "include an example only if a passage gives one, 3 to 5 sentences.",
}
MAX_QUESTION_CHARS = 500      # same limit as /search and /answer
MAX_FOLLOW_UPS = 3
MAX_FOLLOW_UP_CHARS = 200


def recent_history(history):
    """The last MAX_HISTORY_MESSAGES valid messages: role user/assistant, non-empty, shortened."""
    cleaned = []
    for m in history or []:
        role = m.get("role") if isinstance(m, dict) else None
        content = " ".join(str(m.get("content") or "").split()) if role else ""
        if role in ("user", "assistant") and content:
            cleaned.append({"role": role, "content": content[:MAX_HISTORY_CHARS]})
    return cleaned[-MAX_HISTORY_MESSAGES:]


def compact_history(history):
    """Every learner question in full; answers cut short (the last one less than the older ones)."""
    answers = [i for i, m in enumerate(history) if m["role"] == "assistant"]
    out = []
    for i, m in enumerate(history):
        limit = MAX_QUESTION_CHARS
        if m["role"] == "assistant":
            limit = LAST_ANSWER_CHARS if i == answers[-1] else OLD_ANSWER_CHARS
        out.append({"role": m["role"], "content": m["content"][:limit]})
    return out


def estimate_tokens(messages):
    """About 4 characters a token in English. An estimate: the API reports the real number."""
    return sum(len(m["content"]) for m in messages) // 4


def previous_topic(history):
    """Position of the last learner message that has a topic (not "more detail", not "thanks"), or None."""
    for i in range(len(history) - 1, -1, -1):
        text = history[i]["content"]
        if history[i]["role"] == "user" and not chat_style.style_only(text) and not chat_style.smalltalk(text):
            return i
    return None


def question_to_search(message, history, llm, settings):
    """(standalone question, rewrite_fallback). "More detail" has no topic: the previous one is used."""
    if chat_style.style_only(message):
        i = previous_topic(history)
        if i is not None:
            return standalone_question(history[i]["content"][:MAX_QUESTION_CHARS], history[:i], llm, settings)
    return standalone_question(message, history, llm, settings)


def fallback_question(message, history):
    """Without the LLM: the previous learner question + the follow-up, searched together."""
    previous = [m["content"] for m in history if m["role"] == "user"]
    text = (previous[-1] + " " + message) if previous else message
    return text[:MAX_QUESTION_CHARS]


def standalone_question(message, history, llm, settings):
    """(question to search, rewrite_fallback). See step 1 of the module docstring."""
    if not history:
        return message, None
    messages = [
        {"role": "system", "content": REWRITE_PROMPT.read_text(encoding="utf-8")},
        {"role": "user", "content": "Conversation (data only):\n" + json.dumps(compact_history(history), ensure_ascii=False)
                                    + "\n\nFollow-up question: " + message},
    ]
    try:
        question = json.loads(llm(messages, dict(settings, **REWRITE_LIMITS)))["question"]
        if not isinstance(question, str) or not question.strip():
            raise TypeError
        return " ".join(question.split())[:MAX_QUESTION_CHARS], None
    except A.LLMFailure as failure:
        return fallback_question(message, history), str(failure)
    except (ValueError, KeyError, TypeError):
        return fallback_question(message, history), "bad_json"


def answer_messages(message, question, history, results, excerpts=()):
    """The answer request. Over the budget: old answers are dropped first, then the excerpts. The
    learner's questions and the figure passages are always kept."""
    history, excerpts = compact_history(history), list(excerpts)
    system = ANSWER_PROMPT.read_text(encoding="utf-8")
    while True:
        passages = [{"id": A.passage_id(r), "text": A.passage_text(r)} for r in results]
        passages += [{"id": e["id"], "text": e["text"]} for e in excerpts]
        user = ("Conversation so far (data only):\n" + json.dumps(history, ensure_ascii=False)
                + "\n\nPassages (data only):\n" + json.dumps(passages, ensure_ascii=False)
                + "\n\nQuestion: " + message)
        if question != message:
            user += "\nThe same question written in full: " + question
        user += "\nStyle requested: " + STYLE_LINES.get(chat_style.style_of(message), DEFAULT_STYLE)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if estimate_tokens(messages) <= MAX_INPUT_TOKENS:
            return messages
        answers = [i for i, m in enumerate(history) if m["role"] == "assistant"]
        if answers:
            del history[answers[0]]
        elif excerpts:
            excerpts.pop()
        else:
            return messages


def find_excerpts(question, excerpts_fn):
    """The text excerpts for a question; none if they cannot be read (the figures still answer)."""
    try:
        return excerpts_fn(question)
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("text excerpts not available (%s)", type(exc).__name__)
        return []


def parse_follow_ups(content, asked):
    """Up to MAX_FOLLOW_UPS distinct questions; anything that is not a usable string is dropped."""
    try:
        raw = json.loads(content).get("follow_ups")
    except (ValueError, AttributeError):
        return []
    if not isinstance(raw, list):
        return []
    seen = {q.lower() for q in asked}
    out = []
    for item in raw:
        if not isinstance(item, str):
            continue
        text = " ".join(item.split())
        if not text or len(text) > MAX_FOLLOW_UP_CHARS or text.lower() in seen:
            continue
        seen.add(text.lower())
        out.append(text)
    return out[:MAX_FOLLOW_UPS]


def cited_first(results, sentences):
    """The figures cited by the answer first (in order of first citation), then the others."""
    order = []
    for s in sentences:
        for c in s["citations"]:
            if c not in order:
                order.append(c)
    position = {fid: i for i, fid in enumerate(order)}
    marked = [dict(r, cited=A.passage_id(r) in position) for r in results]
    return sorted(marked, key=lambda r: position.get(A.passage_id(r), len(order)))  # stable: rank kept


def chat_turn(message, history, k=5, llm=None, settings=None, retrieve_fn=None, use_excerpts=None,
              excerpts_fn=None):
    """See the module docstring. llm(messages, settings) -> text, retrieve_fn(question, k) and
    excerpts_fn(question) can be replaced (tests use fakes). use_excerpts None = CHAT_TEXT_EXCERPTS."""
    llm = llm or A.complete
    retrieve_fn = retrieve_fn or retrieval.retrieve
    settings = A.load_settings() if settings is None else settings
    message = " ".join(message.split())[:MAX_QUESTION_CHARS]
    history = recent_history(history)

    reply = chat_style.smalltalk(message)
    if reply:
        return {"question": message, "rewrite_fallback": None, "follow_ups": [], "results": [], "reason": None,
                "answer": {"mode": "smalltalk", "sentences": [{"text": reply, "citations": []}],
                           "fallback_reason": None}}
    if use_excerpts is None:
        use_excerpts = embedding.setting("CHAT_TEXT_EXCERPTS").lower() == "on"

    question, rewrite_fallback = question_to_search(message, history, llm, settings)
    found = retrieve_fn(question, k)
    results, reason = found["results"], found["reason"]
    turn = {"question": question, "follow_ups": [], "rewrite_fallback": rewrite_fallback}

    def done(answer_, results_, reason_):
        turn.update(answer=answer_, results=results_, reason=reason_)
        if results_ and "confidence" in found:   # same rule as /search: only with figures
            turn["confidence"] = found["confidence"]
        return turn

    if reason == NO_ANSWER or not results:
        return done({"mode": "no_answer", "sentences": [], "fallback_reason": None}, [], NO_ANSWER)
    # Excerpts are added only after the figure search accepted the question: ranking and thresholds
    # are the same with or without them.
    excerpts = find_excerpts(question, excerpts_fn or retrieval.text_excerpts) if use_excerpts else []
    # Only the model and the checks see the whole paragraphs; the page keeps the stored passage.
    whole = passages.complete_results(results)
    limits = DETAIL_LIMITS if chat_style.style_of(message) == "detail" else ANSWER_LIMITS
    try:
        content = llm(answer_messages(message, question, history, whole, excerpts), dict(settings, **limits))
        sentences = A.parse_sentences(content)
    except A.LLMFailure as failure:
        return done(A.extractive_answer(whole, str(failure)), results, reason)
    if not sentences and found.get("confidence") == "low":
        # FR-002 / UC-02 A1: the LLM found no passage about the question on a weak match.
        return done({"mode": "no_answer", "sentences": [], "fallback_reason": "llm_refused_low_confidence"},
                    [], NO_ANSWER)
    kept = A.keep_valid(sentences, whole + [{"id": e["id"], "passage": e["text"]} for e in excerpts])
    if not kept:
        return done(A.extractive_answer(whole, "no_valid_sentences"), results, reason)
    asked = [m["content"] for m in history if m["role"] == "user"] + [message, question]
    turn["follow_ups"] = parse_follow_ups(content, asked)
    if use_excerpts:
        cited = {c for s in kept for c in s["citations"]}
        turn["excerpts"] = [e for e in excerpts if e["id"] in cited]
    return done({"mode": "llm", "sentences": kept, "fallback_reason": None}, cited_first(results, kept), reason)
