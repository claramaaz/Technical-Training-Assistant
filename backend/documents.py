"""Documents the user can download (from FR-006, FR-007 and FR-009). The files themselves are built in backend/docfiles.py.

Everybody     GET  /documents/chat/{id}      Word   study notes: the questions and answers of a saved chat
              POST /documents/study-guide    Word   a guide on a topic, one section per question
              POST /documents/quiz           Word   multiple-choice questions, the answers at the end
              GET  /documents/figures        Excel  every figure of the handbooks, with its page
Admin         GET  /admin/reports/usage      Excel  the analytics of a period
              GET  /admin/reports/handbooks  Excel  the coverage, and the figures that need a check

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
from datetime import date, datetime
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from backend import analytics, auth, conversations, coverage, retrieval
from backend import answer as A
from backend.chat import PROMPTS, chat_turn
from backend.docfiles import DOCX, XLSX, ExcelFile, WordFile, today
from migrate import connection_string  # the folder is added to sys.path by backend.auth

router = APIRouter()
log = logging.getLogger("uvicorn.error")

PLAN_PROMPT = PROMPTS / "document_plan_v1.txt"
QUIZ_PROMPT = PROMPTS / "document_quiz_v1.txt"
QUIZ_CHECK_PROMPT = PROMPTS / "document_quiz_check_v1.txt"
SECTIONS = 4
QUIZ_PASSAGES = 10
QUIZ_QUESTIONS = 8
QUIZ_MINIMUM = 3
MAX_ROWS = 5000
writing = threading.Lock()

NOTHING_FOUND = ("The handbooks have nothing clear enough on this topic. Try the name of a system, a part or a "
                 "flight principle, such as \"altimeter\" or \"wing flaps\".")
LLM_DOWN = "The writing service is busy or not available. Please try again in a minute."


def connect():
    return psycopg.connect(connection_string())


def send(content, media_type, name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_name).strip("-")[:80] or "document"
    extension = "docx" if media_type == DOCX else "xlsx"
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{slug}.{extension}"', "Cache-Control": "no-store"})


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


@router.get("/documents/chat/{conversation_id}")
def study_notes(conversation_id: UUID, user=Depends(auth.current_user)):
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
    return send(word.bytes(), DOCX, f"Study notes {chat['title']}")


class TopicBody(BaseModel):
    topic: str = Field(min_length=2, max_length=120)


def one_at_a_time():
    if not writing.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Another document is being written right now. Try again in a minute.")
    try:
        yield
    finally:
        writing.release()


def topic_of(body):
    topic = " ".join(body.topic.split())
    if len(topic) < 2:
        raise HTTPException(status_code=422, detail="Please type a topic.")
    return topic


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


@router.post("/documents/study-guide", dependencies=[Depends(one_at_a_time)])
def study_guide(body: TopicBody, user=Depends(auth.current_user)):
    topic, settings = topic_of(body), A.load_settings()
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
    return send(word.bytes(), DOCX, f"Study guide {topic}")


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


@router.post("/documents/quiz", dependencies=[Depends(one_at_a_time)])
def quiz(body: TopicBody, user=Depends(auth.current_user)):
    topic, settings = topic_of(body), A.load_settings()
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
    return send(word.bytes(), DOCX, f"Quiz {topic}")


FIGURES_SQL = """
    SELECT f.handbook, f.document_id, f.chapter, f.figure_number, f.caption, f.printed_page, f.pdf_page, d.source_url
    FROM searchable_figures f JOIN documents d ON d.id = f.document_id"""


def in_order(rows, number):
    """Handbook, then figure 4-2 before 4-10 (number: position of the figure number in a row)."""
    return sorted(rows, key=lambda r: (r[0], coverage._figure_order(r[number])))


@router.get("/documents/figures")
def figure_index(user=Depends(auth.current_user)):
    with connect() as conn:
        rows = in_order(conn.execute(FIGURES_SQL).fetchall(), 3)
    book = ExcelFile()
    book.table("Figures", [("Handbook", 38), ("Handbook number", 20), ("Chapter", 16), ("Figure", 10), ("Caption", 80),
                           ("Printed page", 13), ("FAA document", 18)],
               [(title, doc, coverage.chapter_label(chapter), number, caption, page, f"{url}#page={pdf_page}")
                for title, doc, chapter, number, caption, page, pdf_page, url in rows], links={6: "Open the page"})
    return send(book.bytes(), XLSX, "FAA handbook figures")


@router.get("/admin/reports/usage")
def usage_report(start: str = Query(..., alias="from"), end: str = Query(..., alias="to"),
                 user=Depends(auth.require_admin)):
    try:
        first, last = analytics.check_period(analytics.parse_day(start, "from"), analytics.parse_day(end, "to"))
    except analytics.PeriodError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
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
    return send(book.bytes(), XLSX, f"Usage report {first} to {last}")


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


@router.get("/admin/reports/handbooks")
def handbook_report(user=Depends(auth.require_admin)):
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
    return send(book.bytes(), XLSX, f"Handbook report {date.today()}")
