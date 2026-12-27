"""Documents the user can download (from FR-006, FR-007 and FR-009). The files are built in backend/docfiles.py.

Kinds (KINDS): study-guide, quiz and notes (Word), figures (Excel); for an Admin also usage and handbooks (Excel).
Two ways to make one: asking in the chat (from_chat(), called by POST /chat), or POST /documents.
Every file is kept in user_files (migration 017), for its owner only, the latest MAX_FILES of them.
    GET    /documents         the list, newest first, without the contents
    POST   /documents         {kind, topic?, conversation_id?, days?} makes one
    GET    /documents/{id}    the file
    DELETE /documents/{id}
    GET    /admin/reports/usage?from=&to=    the usage report of the Analytics page, not kept

Every fact keeps its source. The guide is made of ordinary chat answers (backend/chat.py), so each sentence
is cited and has passed the numeric guard (BR-004). The quiz has the same checks in valid_questions(), then a
second LLM request answers it without the key: a question with two right options is left out.
Only one guide or quiz is written at a time, so that documents do not use up the LLM limit of the chat.
"""
import json
import logging
import random
import re
import threading
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from backend import analytics, auth, conversations, coverage, retrieval
from backend import answer as A
from backend.chat import PROMPTS, chat_turn
from backend.docfiles import DOCX, XLSX, ExcelFile, WordFile, clean, today
from migrate import connection_string  # the folder is added to sys.path by backend.auth

router = APIRouter()
log = logging.getLogger("uvicorn.error")

REQUEST_PROMPT = PROMPTS / "document_request_v1.txt"
PLAN_PROMPT = PROMPTS / "document_plan_v1.txt"
QUIZ_PROMPT = PROMPTS / "document_quiz_v1.txt"
QUIZ_CHECK_PROMPT = PROMPTS / "document_quiz_check_v1.txt"
SECTIONS = 4
QUIZ_PASSAGES = 10
QUIZ_QUESTIONS = 8
QUIZ_MINIMUM = 3
MAX_ROWS = 5000
MAX_TOPIC = 120
MAX_FILES = 50                 # kept per user
FIGURES_ON_TOPIC = 30
ADMIN_KINDS = ("usage", "handbooks")
KINDS = ("study-guide", "quiz", "notes", "figures", *ADMIN_KINDS)
writing = threading.Lock()

NOTHING_FOUND = ("The handbooks have nothing clear enough on this topic. Try the name of a system, a part or a "
                 "flight principle, such as \"altimeter\" or \"wing flaps\".")
LLM_DOWN = "The writing service is busy or not available. Please try again in a minute."


def connect():
    return psycopg.connect(connection_string())


@dataclass
class File:
    title: str
    details: str          # one short line shown under the title
    content: bytes
    media_type: str


def filename(title, media_type):
    ascii_name = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_name).strip("-")[:80] or "document"
    extension = "docx" if media_type == DOCX else "xlsx"
    return f"{slug}.{extension}"


def send(content, media_type, name):
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})


def count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


class Sources:
    """The numbers [1], [2]... of a document, in order of first use, and the list at its end."""

    def __init__(self):
        self.results = []

    def number(self, result):
        ids = [r["id"] for r in self.results]
        if result["id"] not in ids:
            self.results.append(result)
            return len(self.results)
        return ids.index(result["id"]) + 1

    def write(self, word):
        if not self.results:
            return
        word.heading("Sources")
        for i, r in enumerate(self.results, 1):
            word.source(i, f"{r['handbook']} ({r['handbook_id']}), page {r['printed_page']}. {r['caption']}",
                        r.get("source_pdf_url"))


def write_answer(word, turn, sources, pictures):
    """The text of an answer with its citations, then the main figure (once per document)."""
    results = {r["id"]: r for r in turn["results"]}
    sentences = turn["answer"]["sentences"]
    if turn["answer"]["mode"] == "extractive":       # no LLM: only the best passage, not all of them
        best = turn["results"][0]["id"] if turn["results"] else None
        sentences = [s for s in sentences if s["citations"] == [best]]
        word.note("Quoted from the handbook:")
    parts = []
    for s in sentences:
        marks = "".join(f"[{sources.number(results[c])}]" for c in s["citations"] if c in results)
        text = A.CITATION_MARKS.sub("", s["text"]).strip()
        parts.append(re.sub(r"\s+([.,;:!?])", r"\1", text) + (" " + marks if marks else ""))
    word.text(" ".join(parts))
    figures = [r for r in turn["results"] if r.get("kind") != "text"]
    if figures and (figures[0].get("cited") or len(figures) == len(turn["results"])):   # not a weak, unused match
        main = figures[0]
        path = retrieval.image_path_for(main["id"])
        if path and main["id"] not in pictures and word.image(path, f"{main['caption']} [{sources.number(main)}]"):
            pictures.add(main["id"])


def answered(turn):
    return turn["answer"]["mode"] in ("llm", "extractive") and bool(turn["answer"]["sentences"])


def study_notes(conversation_id, user):
    chat = conversations.open_chat(conversation_id, user)       # 404 for the chat of somebody else
    good = [t for t in chat["turns"] if answered(t["data"])]
    if not good:
        raise HTTPException(status_code=422, detail="This chat has no answer from the handbooks yet, so there is nothing to put in the notes.")
    word = WordFile("Study notes", f"{chat['title']}\nMade on {today()} from a FlightWise chat. The numbers in brackets refer to the sources at the end.")
    sources, pictures = Sources(), set()
    for t in good:
        word.heading(t["message"])
        write_answer(word, t["data"], sources, pictures)
    open_questions = [t["message"] for t in chat["turns"] if t["data"]["answer"]["mode"] == "no_answer"
                      and t["data"].get("no_answer", {}).get("kind", "question") == "question"]   # not off-topic
    if open_questions:
        word.heading("Still to find out")
        word.text("The handbooks gave no answer to these questions. Ask your instructor.")
        word.bullets(open_questions)
    sources.write(word)
    return File(f"Study notes: {chat['title']}", count(len(good), "answer"), word.bytes(), DOCX)


@contextmanager
def one_at_a_time():
    if not writing.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Another document is being written right now. Try again in a minute.")
    try:
        yield
    finally:
        writing.release()


def ask_llm(prompt, topic, data, settings):
    """The "questions" list of the LLM's JSON answer."""
    messages = [{"role": "system", "content": prompt.read_text(encoding="utf-8")},
                {"role": "user", "content": json.dumps({"topic": topic, **data}, ensure_ascii=False)}]
    try:
        questions = json.loads(A.complete(messages, settings))["questions"]
        if not isinstance(questions, list):
            raise TypeError
        return questions
    except (A.LLMFailure, ValueError, KeyError, TypeError) as exc:
        log.warning("document not written: %s", exc if isinstance(exc, A.LLMFailure) else "bad_json")
        raise HTTPException(status_code=503, detail=LLM_DOWN) from None


def found_for(topic, k):
    found = retrieval.retrieve_with_text(topic, k)
    results = found["results"] + found.get("text", [])
    if not results:
        raise HTTPException(status_code=422, detail=NOTHING_FOUND)
    return results


def not_said_yet(sentences, said):
    """Without the sentences whose words are all in one earlier sentence of the guide. All of them, so that
    "increases" and "decreases" are never taken for the same thing. Adds the kept ones to said."""
    kept = []
    for s in sentences:
        words = set(re.findall(r"[a-z0-9]+", A.CITATION_MARKS.sub(" ", s["text"]).lower())) - {"the", "a", "an", "and", "is", "are", "of"}
        if not any(words <= earlier for earlier in said):
            said.append(words)
            kept.append(s)
    return kept


def study_guide(topic):
    settings = A.load_settings()
    captions = [r["caption"] for r in found_for(topic, 8)]
    questions = [" ".join(q.split())[:200] for q in ask_llm(PLAN_PROMPT, topic, {"captions": captions}, settings)
                 if isinstance(q, str) and q.strip()]
    sections, said = [], []
    for question in list(dict.fromkeys(questions))[:SECTIONS]:
        turn = chat_turn(question, [], 5, settings=settings)
        if not answered(turn):
            continue
        if turn["answer"]["mode"] == "llm":
            turn["answer"]["sentences"] = not_said_yet(turn["answer"]["sentences"], said)
        if turn["answer"]["sentences"]:
            sections.append((question, turn))
    if not sections:
        raise HTTPException(status_code=422, detail=NOTHING_FOUND)
    word = WordFile(topic[:1].upper() + topic[1:],
                    f"Study guide, made on {today()} by FlightWise from the FAA handbooks. The text was written by an AI from the "
                    "pages listed at the end: the numbers in brackets show where to check it.")
    sources, pictures = Sources(), set()
    for question, turn in sections:
        word.heading(question)
        write_answer(word, turn, sources, pictures)
    asked = {q.lower() for q, _ in sections}
    review = list(dict.fromkeys(q for _, t in sections for q in t["follow_ups"] if q.lower() not in asked))[:6]
    if review:
        word.heading("Questions to go further")
        word.bullets(review)
    sources.write(word)
    return File(f"Study guide: {topic}", count(len(sections), "section"), word.bytes(), DOCX)


def valid_questions(raw, results):
    """The quiz questions that can be trusted: 4 different options, a source that was given, and no number
    in the question, the right option or the explanation that is not in that source (BR-004)."""
    by_id = {r["id"]: r for r in results}
    kept, seen = [], set()
    for q in raw:
        try:
            question, explanation = q["question"].strip(), q["explanation"].strip()
            options, right, source = [o.strip() for o in q["options"]], q["answer"], by_id[q["citation"]]
        except (KeyError, TypeError, AttributeError):
            continue
        if type(right) is not int or not 0 <= right < 4 or len(options) != 4 or not all(options):
            continue
        if len({o.lower() for o in options}) != 4 or not question or not explanation or question.lower() in seen:
            continue
        if not A.numbers_in(" ".join((question, options[right], explanation))) <= A.numbers_in(A.passage_text(source)):
            continue
        seen.add(question.lower())
        correct = options[right]
        random.Random(question).shuffle(options)     # LLMs often put the right option first
        kept.append({"question": question, "options": options, "answer": options.index(correct),
                     "explanation": explanation, "source": source})
    return kept[:QUIZ_QUESTIONS]


def one_right_answer(questions, settings):
    """The questions for which a second reading, without the key, finds the same right option and no other."""
    if not questions:
        return []
    asked = [{"id": i, "passage": A.passage_text(q["source"]), "question": q["question"],
              "options": dict(zip("ABCD", q["options"]))} for i, q in enumerate(questions, 1)]
    found = {}
    for item in ask_llm(QUIZ_CHECK_PROMPT, None, {"quiz": asked}, settings):
        if isinstance(item, dict) and isinstance(item.get("id"), int):
            found[item["id"]] = item.get("correct")
    return [q for i, q in enumerate(questions, 1) if found.get(i) == ["ABCD"[q["answer"]]]]


def quiz(topic):
    settings = A.load_settings()
    results = found_for(topic, QUIZ_PASSAGES)
    passages = [{"id": r["id"], "text": A.passage_text(r)} for r in results]
    questions = valid_questions(ask_llm(QUIZ_PROMPT, topic, {"passages": passages}, settings), results)
    questions = one_right_answer(questions, settings)
    if len(questions) < QUIZ_MINIMUM:
        raise HTTPException(status_code=422, detail=NOTHING_FOUND)
    word = WordFile(f"Quiz: {topic}", f"{len(questions)} questions, made on {today()} by FlightWise from the FAA handbooks. "
                    "One right answer each. The answers are at the end.")
    word.text("Name: ______________________________     Date: ______________     "
              f"Score: ______ / {len(questions)}")
    for i, q in enumerate(questions, 1):
        word.text(f"{i}. {q['question']}", bold=True, keep=True)
        for j, option in enumerate(q["options"]):
            p = word.text(f"☐  {'ABCD'[j]}.  {option}", keep=j < 3, indent=0.8)
            p.paragraph_format.space_after = 0 if j < 3 else None
    word.page_break()
    word.heading("Answers")
    word.note("Written by an AI from the pages listed below: the numbers in brackets show where to check each answer.")
    sources = Sources()
    for i, q in enumerate(questions, 1):
        word.text(f"{i}. {'ABCD'[q['answer']]}. {q['options'][q['answer']]}", bold=True, keep=True)
        word.text(f"{q['explanation']} [{sources.number(q['source'])}]")
    sources.write(word)
    return File(f"Quiz: {topic}", count(len(questions), "question"), word.bytes(), DOCX)


FIGURES_SQL = """
    SELECT f.handbook, f.document_id, f.chapter, f.figure_number, f.caption, f.printed_page, f.pdf_page, d.source_url
    FROM searchable_figures f JOIN documents d ON d.id = f.document_id"""


def in_order(rows, number):
    """Handbook, then figure 4-2 before 4-10 (number: position of the figure number in a row)."""
    return sorted(rows, key=lambda r: (r[0], coverage._figure_order(r[number])))


def figure_list(topic=None):
    """All the figures, or those that match the topic, best match first."""
    if topic:
        rows = [(r["handbook"], r["handbook_id"], r["figure_id"].partition("-")[0], r["figure_id"], r["caption"],
                 r["printed_page"], r["source_pdf_url"])
                for r in retrieval.retrieve(topic, FIGURES_ON_TOPIC)["results"] if r["score"] >= retrieval.THRESHOLD]
        if not rows:
            raise HTTPException(status_code=422, detail=NOTHING_FOUND)
    else:
        with connect() as conn:
            rows = [(*r[:6], f"{r[7]}#page={r[6]}") for r in in_order(conn.execute(FIGURES_SQL).fetchall(), 3)]
    book = ExcelFile()
    book.table("Figures", [("Handbook", 38), ("Handbook number", 20), ("Chapter", 16), ("Figure", 10), ("Caption", 80),
                           ("Printed page", 13), ("FAA document", 18)],
               [(*r[:2], coverage.chapter_label(r[2]), *r[3:]) for r in rows], links={6: "Open the page"})
    return File(f"Figures: {topic}" if topic else "All handbook figures", count(len(rows), "figure"), book.bytes(), XLSX)


@router.get("/admin/reports/usage")
def download_usage(start: str = Query(..., alias="from"), end: str = Query(..., alias="to"),
                   user=Depends(auth.require_admin)):
    try:
        file = usage_report(*analytics.check_period(analytics.parse_day(start, "from"), analytics.parse_day(end, "to")))
    except analytics.PeriodError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return send(file.content, file.media_type, filename(file.title, file.media_type))


def usage_report(first, last):
    data = analytics.summary(first, last, limit=MAX_ROWS)
    totals, good, bad = data["totals"], data["ratings"]["good"], data["ratings"]["bad"]
    asked = totals["questions"]
    book = ExcelFile()
    book.facts("Summary", "FlightWise usage report", [
        ("Period", f"{first} to {last}", "Days are counted in UTC, both included."),
        ("Questions asked", asked, "Every question sent to the assistant."),
        ("Answered", totals["answered"], "An answer was found with good confidence."),
        ("Low confidence", totals["low_confidence"], "An answer was shown with a warning."),
        ("No answer found", totals["no_answer"], "See the sheet \"No answer\": topics to add or explain in class."),
        ("Share with no answer", data["no_answer_rate"], "No answer found / questions asked."),
        ("Failed", totals["error"], "The system had an error."),
        ("Failure rate", data["failure_rate"], "Failed / questions asked."),
        ("Median time to answer (s)", seconds(data["latency_ms"]["p50"]), "Half of the answers were faster than this."),
        ("95% answered within (s)", seconds(data["latency_ms"]["p95"]), "Only 1 answer in 20 took longer."),
        ("Rated good", good, "Answers marked good by users."),
        ("Rated bad", bad, "Answers marked bad: see the sheet \"Rated bad\"."),
        ("Share rated good", good / (good + bad) if good + bad else None, "Good / all ratings."),
    ], percent=("Share with no answer", "Failure rate", "Share rated good"))
    days = data["per_day"]
    sheet = book.table("Per day", [("Day", 14), ("Questions", 12), ("No answer", 12), ("Errors", 10), ("Median time (s)", 16)],
                       [(date.fromisoformat(d["day"]), d["questions"], d["no_answer"], d["errors"], seconds(d["p50_ms"]))
                        for d in days])
    book.bar_chart(sheet, "Questions per day", 2, len(days), "G2")
    columns = [("Asked at (UTC)", 18), ("Question", 70), ("Searched as", 50), ("Best match", 12)]
    book.table("No answer", columns, [(at(q["asked_at"]), q["query"], q["rewritten_query"], q["top_score"]) for q in data["unanswered"]])
    book.table("Failed", columns[:3] + [("Error", 26)],
               [(at(q["asked_at"]), q["query"], q["rewritten_query"], q["error"]) for q in data["failed"]])
    book.table("Rated bad", columns[:3] + [("Rated at (UTC)", 18)],      # without the email of the learner
               [(at(q["asked_at"]), q["query"], q["rewritten_query"], at(q["rated_at"])) for q in data["bad_responses"]])
    return File(f"Usage report {first} to {last}", count(asked, "question"), book.bytes(), XLSX)


def at(iso):
    return datetime.fromisoformat(iso)


def seconds(ms):
    return None if ms is None else round(ms / 1000, 1)


TO_CHECK_SQL = """
    SELECT d.title, f.document_id, f.figure_number, f.caption, f.printed_page, f.status, f.needs_review,
           (SELECT count(*) FROM figure_flags fl WHERE fl.figure_id = f.id AND fl.status = 'open') AS reports
    FROM figures f JOIN documents d ON d.id = f.document_id
    WHERE NOT f.hidden AND (f.needs_review OR f.status <> 'bound'
          OR EXISTS (SELECT 1 FROM figure_flags fl WHERE fl.figure_id = f.id AND fl.status = 'open'))"""


def handbook_report():
    handbooks = coverage.summary()["handbooks"]
    with connect() as conn:
        about = {r[0]: r[1:] for r in conn.execute("SELECT id, licence, retrieved_at, source_url FROM documents").fetchall()}
        problems = in_order(conn.execute(TO_CHECK_SQL).fetchall(), 2)
    counts = [("Pages", 10), ("Figures", 10), ("With caption", 13), ("Share with caption", 13), ("To review", 11), ("Reported", 11)]

    def numbers(x):
        return (x["pages"], x["figures"], x["bound"], x["bound"] / x["figures"] if x["figures"] else None,
                x["needs_review"], x["reported"])

    book = ExcelFile()
    book.table("Handbooks", [("Handbook", 38), ("Handbook number", 20), ("In the search", 12), *counts,
                             ("Licence", 40), ("Retrieved (UTC)", 18), ("Source", 14)],
               [(h["title"], h["id"], "Yes" if h["searchable"] else "No", *numbers(h), *about.get(h["id"], (None,) * 3))
                for h in handbooks], links={11: "Open"}, percent=(6,))
    book.table("Chapters", [("Handbook", 38), ("Chapter", 16), *counts],
               [(h["title"], c["label"], *numbers(c)) for h in handbooks for c in h["chapters"]], percent=(5,))
    book.table("Figures to check", [("Handbook", 38), ("Handbook number", 20), ("Figure", 10), ("Caption", 70), ("Printed page", 13),
                                    ("Caption status", 16), ("Marked for review", 12), ("Open reports", 12)],
               [(*r[:6], "Yes" if r[6] else "No", r[7]) for r in problems])
    return File(f"Handbook report {date.today()}", f"{count(len(problems), 'figure')} to check", book.bytes(), XLSX)


# ---- making, keeping and listing the files ----

def make(kind, user, topic=None, conversation_id=None, days=None):
    """Builds and keeps one file. Returns what the page shows of it. HTTPException with a clear message if not possible."""
    if kind not in KINDS or (kind in ADMIN_KINDS and user["role"] != "admin"):
        raise HTTPException(status_code=403, detail="This report is only for Admin accounts.")
    topic = " ".join((topic or "").split())[:MAX_TOPIC]
    if kind in ("study-guide", "quiz"):
        if len(topic) < 2:
            raise HTTPException(status_code=422, detail="Please give a topic.")
        with one_at_a_time():
            file = study_guide(topic) if kind == "study-guide" else quiz(topic)
    elif kind == "notes":
        if conversation_id is None:
            raise HTTPException(status_code=422, detail="Please choose a chat.")
        file = study_notes(conversation_id, user)
    elif kind == "figures":
        file = figure_list(topic or None)
    elif kind == "usage":
        last = datetime.now(timezone.utc).date()
        file = usage_report(last - timedelta(days=min(max(days or 30, 1), analytics.MAX_DAYS) - 1), last)
    else:
        file = handbook_report()
    return keep(file, kind, user)


COLUMNS = ("id", "kind", "title", "details", "filename", "bytes", "created_at")
SHOWN_SQL = "id, kind, title, details, filename, octet_length(content), created_at"


def keep(file, kind, user):
    with connect() as conn:
        row = conn.execute(f"""INSERT INTO user_files (user_id, kind, title, details, filename, media_type, content)
                               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING {SHOWN_SQL}""",
                           (user["id"], kind, clean(file.title), file.details, filename(file.title, file.media_type),
                            file.media_type, file.content)).fetchone()
        conn.execute("""DELETE FROM user_files WHERE user_id = %(u)s AND id NOT IN
                        (SELECT id FROM user_files WHERE user_id = %(u)s ORDER BY created_at DESC LIMIT %(n)s)""",
                     {"u": user["id"], "n": MAX_FILES})
    return dict(zip(COLUMNS, row))


class NewDocument(BaseModel):
    kind: Literal["study-guide", "quiz", "notes", "figures", "usage", "handbooks"]
    topic: str | None = Field(default=None, max_length=MAX_TOPIC)
    conversation_id: UUID | None = None
    days: int | None = Field(default=None, ge=1, le=analytics.MAX_DAYS)


@router.post("/documents", status_code=201)
def create_document(body: NewDocument, user=Depends(auth.current_user)):
    return make(body.kind, user, body.topic, body.conversation_id, body.days)


@router.get("/documents")
def list_documents(user=Depends(auth.current_user)):
    with connect() as conn:
        rows = conn.execute(f"SELECT {SHOWN_SQL} FROM user_files WHERE user_id = %s ORDER BY created_at DESC",
                            (user["id"],)).fetchall()
    return {"documents": [dict(zip(COLUMNS, row)) for row in rows], "kept": MAX_FILES}


@router.get("/documents/{file_id}")
def download_document(file_id: UUID, user=Depends(auth.current_user)):
    with connect() as conn:
        row = conn.execute("SELECT content, media_type, filename FROM user_files WHERE id = %s AND user_id = %s",
                           (file_id, user["id"])).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="This document was deleted. Ask for it again.")
    return send(*row)


@router.delete("/documents/{file_id}")
def delete_document(file_id: UUID, user=Depends(auth.current_user)):
    with connect() as conn:
        if conn.execute("DELETE FROM user_files WHERE id = %s AND user_id = %s", (file_id, user["id"])).rowcount == 0:
            raise HTTPException(status_code=404, detail="This document was already deleted.")
    return {"status": "deleted"}


# ---- asking for a file in the chat ----

# Only a message with one of these words is shown to the LLM to decide if it asks for a file, so an ordinary
# question costs nothing more. "What is a pilot report?" passes here, and the LLM then says "none".
MAYBE_A_FILE = re.compile(
    r"\b(?:quiz\w*|mcqs?|multiple[- ]choice|test me|exam|worksheet|study[- ]?guide|guide|notes|report|documents?|docx?|word|"
    r"excel|xlsx?|spreadsheet|pdf|power ?point|slides?|files?|download|export|handout|figure list|list of (?:the )?(?:figures|diagrams)|"
    r"(?:save|print) (?:this|the|our))\b", re.IGNORECASE)
OTHER_FORMAT = re.compile(r"\b(?:pdf|power ?point|pptx?|slides?)\b", re.IGNORECASE)
WHICH_TOPIC = "Which topic should the {} cover?"
NAMES = {"study-guide": "study guide", "quiz": "quiz"}


def wanted_file(message, history):
    """{"kind", "topic", "days"} if the message asks for a file, else None."""
    last = next((m["content"] for m in reversed(history) if m["role"] == "assistant"), "")
    if not MAYBE_A_FILE.search(message) and last not in [WHICH_TOPIC.format(n) for n in NAMES.values()]:
        return None
    messages = [{"role": "system", "content": REQUEST_PROMPT.read_text(encoding="utf-8")},
                {"role": "user", "content": json.dumps({"conversation": history[-6:], "message": message}, ensure_ascii=False)}]
    try:
        asked = json.loads(A.complete(messages, A.load_settings()))
        kind, topic, days = asked["kind"], asked.get("topic"), asked.get("days")
    except (A.LLMFailure, ValueError, KeyError, TypeError, AttributeError):
        return None                      # then it is an ordinary message
    if kind not in KINDS:
        return None
    return {"kind": kind, "topic": topic if isinstance(topic, str) else None,
            "days": days if type(days) is int else None}


def from_chat(message, history, user, conversation_id=None):
    """The chat turn with the file the message asks for (key "document"), or None if it asks for none.
    When the file cannot be made, the turn says why, as a normal reply of the assistant."""
    asked = wanted_file(message, history)
    if asked is None:
        return None
    kind, topic = asked["kind"], asked["topic"]
    turn = {"question": message, "results": [], "reason": None, "follow_ups": [], "rewrite_fallback": None}

    def say(text, mode="chat"):
        return dict(turn, answer={"mode": mode, "sentences": [{"text": text, "citations": []}], "fallback_reason": None})

    if kind in NAMES and not (topic or "").strip():
        return say(WHICH_TOPIC.format(NAMES[kind]))
    if kind == "notes" and conversation_id is None:
        return say("This chat is not saved, so I cannot put it in a file.")
    try:
        document = make(kind, user, topic, conversation_id, asked["days"])
    except HTTPException as exc:
        return say(exc.detail)
    turn["document"] = document
    about = " ".join((topic or "").split())
    text = {
        "study-guide": f"Here is your study guide on {about}, with figures and the pages to check.",
        "quiz": f"Here is your quiz on {about}: {document['details']}, with the answers at the end.",
        "notes": "Here are the notes of this chat, with the figures and the sources.",
        "figures": f"Here are the handbook figures about {about}, with their pages." if about
                   else "Here is the list of all the handbook figures, with their pages.",
        "usage": "Here is the usage report.",
        "handbooks": "Here is the handbook report.",
    }[kind]
    if OTHER_FORMAT.search(message):
        text += " I can only make Word and Excel files: open it and choose Save as for another format."
    other = {"study-guide": "quiz", "quiz": "study guide"}.get(kind)
    if other:
        turn["follow_ups"] = [f"Make a {other} on {about}"]
    return say(text, "document")
