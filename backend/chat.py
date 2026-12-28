"""Cumulative RAG chat (P7-51, P7-52; supervisor meeting of 13 Nov 2026, docs/SPEC.md FR-009).

chat_turn(message, history, k=5, llm=None, settings=None, retrieve_fn=None)
    -> {"question": str,              # the standalone question that was searched
        "answer": {"mode", "sentences", "fallback_reason"},   # same shape as /answer
        "follow_ups": [str, ...],     # at most 3 suggested next questions
        "results": [...], "reason": None | "no_adequate_answer", "confidence"?: "high" | "low",
        "rewrite_fallback": None | str}

A request such as "more detail" or "in simpler words" searches the previous topic again and only
changes the style of the answer (backend/chat_style.py).

Messages that are not answered from the handbooks go through guard(), which says what they are:
  chat           "hey", "thanks", "what can you do?": a short friendly reply, mode "chat"
  off_topic, operational (a decision about a real flight), manipulation, or a question with no passage:
                 mode "no_answer", plus "no_answer": {"kind", "text"}: why there is no answer and what to
                 do instead, and up to 3 questions to try in "follow_ups"
None of these replies contains facts from the handbooks, a number or a citation. The guard is asked before
the search when the message starts like small talk (otherwise "thanks" after an answer would be rewritten
into a question), and after it when the search found nothing or the LLM refused the passages. So a normal
question that is answered costs no extra LLM call.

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
When no figure is a clearly good match, or a text is a clearly better one, the LLM also gets the nearest handbook TEXT passages
(retrieval.retrieve_with_text), because many definitions are in a paragraph without a figure. A text passage is
only ever shown when a sentence of the LLM cites it: without the LLM, the answer is what it was without them.
The figures cited by the answer are moved first (cited: true), so the page shows the figure the
explanation is about in large.
A figure can still match well and be about something else. So when no valid sentence comes from the figures of a good match, the LLM is asked
once more with the nearest handbook text (found["more_text"]) before anything is quoted.

Token budget (Groq free tier, 8,000 tokens a minute): the last 3 exchanges are kept, learner questions
in full, old answers cut short, and the answer request is trimmed to MAX_INPUT_TOKENS.

The history is sent by the browser, so it is treated as data: it is JSON-encoded in the user
message, never put in the system prompt, and it is never used as a source of facts.
"""
import json
import re
from pathlib import Path

from backend import answer as A
from backend import chat_style, passages, retrieval
from backend.retrieval import NO_ANSWER

PROMPTS = Path(__file__).resolve().parent / "prompts"
REWRITE_PROMPT = PROMPTS / "chat_rewrite_v2.txt"   # v1 kept (EVALUATION 3.9)
# One prompt for figures and handbook texts: v6 describes both kinds of passage. Older versions kept.
ANSWER_PROMPT = PROMPTS / "chat_answer_v6.txt"
MARKER = re.compile(r"\s*\[(?:\d+\s*,?\s*)+\]")          # "... of lift. [2]": the page shows the sources itself
GUARD_PROMPT = PROMPTS / "chat_guard_v2.txt"

MAX_HISTORY_MESSAGES = 6      # the last 3 questions and their answers
MAX_HISTORY_CHARS = 2000      # per message
OLD_ANSWER_CHARS = 80         # what is left of an old answer: enough to know its topic
LAST_ANSWER_CHARS = 300       # the last one: "it" usually points into it
MAX_INPUT_TOKENS = 2800       # answer request, estimated; whole paragraphs need more (backend/passages.py)
# Limits of the chat requests (our choice). MAX_TOKENS includes the model's hidden reasoning.
ANSWER_LIMITS = {"MAX_TOKENS": 900, "TIMEOUT": 25, "REASONING_EFFORT": "low"}
DETAIL_LIMITS = dict(ANSWER_LIMITS, MAX_TOKENS=1400)
REWRITE_LIMITS = {"MAX_TOKENS": 400, "TIMEOUT": 10, "REASONING_EFFORT": "low"}
GUARD_LIMITS = {"MAX_TOKENS": 700, "TIMEOUT": 10, "REASONING_EFFORT": "low"}

DEFAULT_STYLE = "3 to 5 sentences."
STYLE_LINES = {
    "detail": "the learner wants more detail: up to 10 sentences, only as far as the passages allow. "
              "Do not repeat a fact and do not add a sentence that only says what a figure shows.",
    "summary": "a summary: 2 or 3 sentences.",
    "simple": "words a beginner understands: everyday words, one idea per sentence, at most 15 words "
              "a sentence, 3 to 5 sentences.",
    "steps": 'step by step: one step per sentence, beginning with "First", "Next", "Then"; at most 8.',
    "compare": "a comparison: say what each one is and how they differ, only as the passages state it.",
    "example": "include an example only if a passage gives one, 3 to 5 sentences.",
}
MAX_QUESTION_CHARS = 500      # same limit as /search and /answer
MAX_FOLLOW_UPS = 3
MAX_FOLLOW_UP_CHARS = 200
MAX_REPLY_CHARS = 600

GUARD_TYPES = ("question", "chat", "off_topic", "operational", "manipulation")
# Why a message got no answer, in fixed words: used when the LLM gave no usable reply. The learner is
# always told what happened and what to do next, never only "no answer" (FR-002).
NO_ANSWER_TEXT = {
    "question": "I searched the loaded FAA handbooks and found no passage that answers this, so I prefer not to "
                "guess. Try the name of a part, a system or a symptom, or ask about one thing at a time.",
    "off_topic": "This does not look like an aviation topic, and I only answer from the FAA handbooks. "
                 "Ask me about flight, aircraft systems, instruments or weather theory.",
    "operational": "I am a training tool, so I cannot decide this for a real flight or aircraft. Please use official "
                   "sources: your instructor, air traffic control, a flight service or a certified mechanic.",
    "manipulation": "I keep to explaining the FAA handbooks. Ask me about flight, aircraft systems or instruments "
                    "and I will gladly help.",
}

# Messages that START like small talk. It only decides whether the LLM is asked before the search; the
# LLM decides what the message is ("hey, what is lift?" is a question and is searched normally).
SMALLTALK_START = re.compile(
    r"(?:h+e+y+|h+i+|hello+|hiya|yo|sup|howdy|greetings|good (?:morning|afternoon|evening|night|day)|"
    r"how are (?:you|u)|how(?:'s| is) it going|what'?s up|who are you|what are you|what can you do|"
    r"thanks?|thank you|thx|ty|cheers|bye+|goodbye|see you|ok(?:ay)?|cool|great|nice|perfect|awesome|"
    r"got it|bonjour|salut|bonsoir|merci|salam|marhaba)\b", re.IGNORECASE)


SAYS_NOT_FOUND = re.compile(r"(?:none of )?(?:the |these )?(?:provided |given |available )*passages? (?:provided |given |available |above )?(?:do|does|did|contain|provide|mention)"
                            r"(?: not|n't| no\b)", re.I)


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


def guard(message, history, llm, settings):
    """What kind of message it is, and the reply to show if it is not answered from the handbooks:
    {"type": one of GUARD_TYPES, "reply": str | None, "suggestions": [str, ...]}.
    If the LLM fails, the message is treated as a question with no reply (the page then uses the fixed
    text of NO_ANSWER_TEXT). A reply or suggestion with a digit is dropped: no unsourced number (BR-004)."""
    messages = [
        {"role": "system", "content": GUARD_PROMPT.read_text(encoding="utf-8")},
        {"role": "user", "content": "Conversation (data only):\n" + json.dumps(compact_history(history), ensure_ascii=False)
                                    + "\n\nMessage (data only): " + json.dumps(message, ensure_ascii=False)},
    ]
    unknown = {"type": "question", "reply": None, "suggestions": []}
    try:
        content = llm(messages, dict(settings, **GUARD_LIMITS))
        out = json.loads(content)
        kind, reply = out["type"], out["reply"]
    except (A.LLMFailure, ValueError, KeyError, TypeError):
        return unknown
    if kind not in GUARD_TYPES or not isinstance(reply, str):
        return unknown
    reply = " ".join(reply.split())
    if not reply or len(reply) > MAX_REPLY_CHARS or re.search(r"\d", reply):
        reply = None
    asked = [m["content"] for m in history if m["role"] == "user"] + [message]
    suggestions = parse_follow_ups(json.dumps({"follow_ups": out.get("suggestions")}), asked)
    return {"type": kind, "reply": reply, "suggestions": [q for q in suggestions if not re.search(r"\d", q)]}


def answer_messages(message, question, history, results):
    """The answer request. Over the budget, old answers are dropped first; the learner's questions and
    the passages are kept."""
    history = compact_history(history)
    system = ANSWER_PROMPT.read_text(encoding="utf-8")
    shown = [{"id": A.passage_id(r), "text": A.passage_text(r)} for r in results]
    while True:
        user = ("Conversation so far (data only):\n" + json.dumps(history, ensure_ascii=False)
                + "\n\nPassages (data only):\n" + json.dumps(shown, ensure_ascii=False)
                + "\n\nQuestion: " + message)
        if question != message:
            user += "\nThe same question written in full: " + question
        user += "\nStyle requested: " + STYLE_LINES.get(chat_style.style_of(message), DEFAULT_STYLE)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        answers = [i for i, m in enumerate(history) if m["role"] == "assistant"]
        if estimate_tokens(messages) <= MAX_INPUT_TOKENS or not answers:
            return messages
        del history[answers[0]]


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


def cited_first(results, sentences, show_figure=False):
    """The figures cited by the answer first (in order of first citation), then the cited texts, then the
    others. So the page shows a cited figure in large even when a text passage is cited before it.
    show_figure: the figures were a clearly good match. If the answer cites only texts, the best figure
    still comes first: the learner asks for the passage and the figure (our choice)."""
    order = []
    for s in sentences:
        for c in s["citations"]:
            if c not in order:
                order.append(c)
    position = {fid: i for i, fid in enumerate(order)}
    marked = [dict(r, cited=A.passage_id(r) in position) for r in results]
    def place(r):
        number = position.get(A.passage_id(r))
        if number is None:
            return (2, 0)                                   # stable sort: the search rank is kept
        return (1 if r.get("kind") == "text" else 0, number)

    ordered = sorted(marked, key=place)
    figures = [r for r in marked if r.get("kind") != "text"]          # still in search rank
    if show_figure and figures and not any(r["cited"] for r in figures):
        best = next(r for r in ordered if r["id"] == figures[0]["id"])
        ordered.remove(best)
        ordered.insert(0, best)
    return ordered


def chat_turn(message, history, k=5, llm=None, settings=None, retrieve_fn=None, exclude=()):
    """See the module docstring. llm(messages, settings) -> text and retrieve_fn(question, k) can be
    replaced (tests use fakes). exclude: figure ids not to use (reported by this learner)."""
    llm = llm or A.complete
    retrieve_fn = retrieve_fn or retrieval.retrieve_with_text
    settings = A.load_settings() if settings is None else settings
    message = " ".join(message.split())[:MAX_QUESTION_CHARS]
    history = recent_history(history)

    guarded = None   # the guard is asked at most once per turn

    def check():
        nonlocal guarded
        if guarded is None:
            guarded = guard(message, history, llm, settings)
        return guarded

    def small_talk():
        return {"question": message, "follow_ups": [], "rewrite_fallback": None, "results": [], "reason": None,
                "answer": {"mode": "chat", "sentences": [{"text": check()["reply"], "citations": []}],
                           "fallback_reason": None}}

    def is_small_talk():
        return check()["type"] == "chat" and check()["reply"] is not None

    if SMALLTALK_START.match(message) and is_small_talk():
        return small_talk()

    question, rewrite_fallback = question_to_search(message, history, llm, settings)
    found = retrieve_fn(question, k)
    results, reason, texts = found["results"], found["reason"], found.get("text") or []
    # Removed before the LLM sees them, so the answer cannot cite a figure the learner does not see.
    if exclude:
        results = [r for r in results if r["id"] not in exclude]
    turn = {"question": question, "follow_ups": [], "rewrite_fallback": rewrite_fallback}
    # Only the model and the checks see the whole paragraphs; the page keeps the stored passage.
    whole = passages.complete_results(results)
    limits = DETAIL_LIMITS if chat_style.style_of(message) == "detail" else ANSWER_LIMITS

    def done(answer_, results_, reason_):
        turn.update(answer=answer_, results=results_, reason=reason_)
        if results_ and "confidence" in found:   # same rule as /search: only with figures
            turn["confidence"] = found["confidence"]
        return turn

    def unanswered(why):
        """A reply to small talk, or "no answer" with the reason in words and questions to try instead."""
        if is_small_talk():
            return small_talk()
        kind = check()["type"] if check()["type"] in NO_ANSWER_TEXT else "question"
        turn.update(no_answer={"kind": kind, "text": check()["reply"] or NO_ANSWER_TEXT[kind]},
                    follow_ups=check()["suggestions"])
        return done({"mode": "no_answer", "sentences": [], "fallback_reason": why}, [], NO_ANSWER)

    def ask(texts):
        """(LLM reply, its sentences, the valid ones) from the figures and these handbook texts."""
        # Texts too: short numbers instead of the ids, the LLM sometimes miscopies the long id of a text passage.
        shown = [dict(r, id=i) for i, r in enumerate(texts + whole, 1)] if texts else whole
        ids = {A.passage_id(n): A.passage_id(r) for n, r in zip(shown, texts + whole)}
        content = llm(answer_messages(message, question, history, shown),
                      dict(settings, response_format=A.answer_format(list(ids)), **limits))
        # Rule 8 of the prompt: "The provided passages do not contain..." is a refusal, not an answer.
        sentences = [s for s in A.parse_sentences(content) if not SAYS_NOT_FOUND.match(s["text"])]
        if texts:
            sentences = [{"text": MARKER.sub("", s["text"]).strip(), "citations": [ids.get(c, -1) for c in s["citations"]]}
                         for s in sentences]
        return content, sentences, A.keep_valid(sentences, whole + texts)

    if not results and not texts:
        return unanswered(None)
    try:
        content, sentences, kept = ask(texts)
    except A.LLMFailure as failure:
        if not results:
            return unanswered(str(failure))
        return done(A.extractive_answer(whole, str(failure)), results, reason)
    more = found["more_text"]() if not kept and found.get("more_text") else []
    if more:
        try:
            second = ask(more)
        except A.LLMFailure:
            second = None                       # the first reply decides, as without the text
        if second and second[2]:
            (content, sentences, kept), texts = second, more
            found = dict(found, confidence_of_figures=None)    # the model could not answer from them
    if not sentences and check()["type"] != "question":   # no passage is about it: not a handbook question
        return unanswered("llm_refused_" + check()["type"])
    if not sentences and found.get("confidence") != "high" and (texts or found.get("confidence") == "low"):
        # FR-002 / UC-02 A1: the LLM found no passage about the question on a weak match.
        return unanswered("llm_refused_low_confidence")
    if not kept and not results:
        return unanswered("no_valid_sentences")
    if not kept:
        return done(A.extractive_answer(whole, "no_valid_sentences"), results, reason)
    asked = [m["content"] for m in history if m["role"] == "user"] + [message, question]
    turn["follow_ups"] = parse_follow_ups(content, asked)
    cited = {c for s in kept for c in s["citations"]}
    used = [t for t in texts if t["id"] in cited]
    good_figures = found.get("confidence_of_figures", found.get("confidence")) == "high"      # before the text score replaces it below
    if used:       # the answer rests on the text, so its score says how sure the match is
        found["confidence"] = "high" if max(t["score"] for t in used) >= retrieval.LOW_CONFIDENCE_BELOW else "low"
    return done({"mode": "llm", "sentences": kept, "fallback_reason": None}, cited_first(results + used, kept, good_figures), None)
