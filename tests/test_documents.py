"""Word and Excel documents (backend/documents.py), with a fake LLM and a fake search.
The tests that read tables use a temporary database (skipped without PostgreSQL)."""
import io
import json
import uuid
from datetime import datetime, timezone

import docx
import openpyxl
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import analytics, auth, coverage, documents
from backend import app as app_module
from backend import docfiles

LEARNER = {"id": 0, "email": "l@test", "role": "learner"}
RESULTS = [{"id": i, "figure_number": f"8-{i}", "caption": f"Figure 8-{i}. Altimeter part {i}.", "passage": f"Part {i} reads 100 feet.",
            "handbook": "Test Handbook", "handbook_id": "FAA-T", "printed_page": f"8-{i}", "score": 0.9,
            "source_pdf_url": f"https://faa.test/a.pdf#page={i}"} for i in range(1, 9)]


def quiz_item(n, **change):
    return {"question": f"What does part {n} read?", "options": ["100 feet", "Speed", "Heading", "Fuel"], "answer": 0,
            "explanation": "It reads 100 feet.", "citation": n, **change}


def words(content):
    return "\n".join(p.text for p in docx.Document(io.BytesIO(content)).paragraphs)


@pytest.fixture
def client(monkeypatch, tmp_path):
    Image.new("RGB", (400, 300), "white").save(tmp_path / "f.png")
    monkeypatch.setattr(documents.retrieval, "retrieve_with_text", lambda q, k=5: {"results": RESULTS[:k], "reason": None})
    monkeypatch.setattr(documents.retrieval, "image_path_for", lambda i: tmp_path / "f.png")
    monkeypatch.setattr(documents.A, "load_settings", lambda: {})
    monkeypatch.setattr(documents, "keep", lambda file, kind, user: {"id": "x", "kind": kind, "title": file.title,
                                                                      "details": file.details, "file": file})
    return TestClient(app_module.app)


def fake_llm(monkeypatch, quiz=None, check=None, plan=("What is an altimeter?", "What are its parts?")):
    def complete(messages, settings):
        system, data = messages[0]["content"], json.loads(messages[1]["content"])
        if system.startswith("You plan"):
            return json.dumps({"questions": list(plan)})
        if system.startswith("You check"):
            return json.dumps({"questions": check(data["quiz"])})
        return json.dumps({"questions": quiz})
    monkeypatch.setattr(documents.A, "complete", complete)


def all_right(quiz):
    return [{"id": q["id"], "correct": [k for k, v in q["options"].items() if v == "100 feet"]} for q in quiz]


def turn(text, ids, mode="llm", **more):
    return {"question": "q", "answer": {"mode": mode, "sentences": [{"text": f"{text} [{ids[0]}]", "citations": ids}] if ids else [],
            "fallback_reason": None}, "results": [r for r in RESULTS if r["id"] in ids], "follow_ups": ["What is QNH?"], **more}


def test_study_guide_has_sections_figures_and_numbered_sources(client, monkeypatch):
    fake_llm(monkeypatch)
    answers = {"What is an altimeter?": turn("It shows altitude.", [5, 2]), "What are its parts?": turn("It has wafers.", [2])}
    monkeypatch.setattr(documents, "chat_turn", lambda q, *a, **k: answers[q])
    file = documents.make("study-guide", LEARNER, "altimeter")["file"]
    text = words(file.content)
    assert documents.filename(file.title, file.media_type) == "Study-guide-altimeter.docx" and file.details == "2 sections"
    assert "It shows altitude. [1][2]" in text and "It has wafers. [2]" in text          # not the database ids
    assert "[1]  Test Handbook (FAA-T), page 8-5. Figure 8-5." in text and "What is QNH?" in text
    assert len(docx.Document(io.BytesIO(file.content)).inline_shapes) == 1                   # the same figure only once


def test_a_guide_without_any_answer_is_refused_with_advice(client, monkeypatch):
    fake_llm(monkeypatch)
    monkeypatch.setattr(documents, "chat_turn", lambda *a, **k: turn("", [], mode="no_answer"))
    r = client.post("/documents", json={"kind": "study-guide", "topic": "chocolate cake"})
    assert r.status_code == 422 and "Try the name of a system" in r.json()["detail"]


def test_a_sentence_already_said_is_dropped_but_not_its_opposite():
    said = []
    def keep(text):
        return bool(documents.not_said_yet([{"text": text, "citations": [1]}], said))
    assert keep("When pressure increases the altimeter reads lower. [1]")
    assert not keep("The altimeter reads lower when pressure increases. [2]")
    assert keep("When pressure decreases the altimeter reads lower. [1]")


def test_quiz_has_a_key_that_matches_the_shuffled_options(client, monkeypatch):
    fake_llm(monkeypatch, quiz=[quiz_item(n) for n in range(1, 6)], check=all_right)
    questions, _, answers = words(documents.make("quiz", LEARNER, "altimeter")["file"].content).partition("Answers\n")
    lines = questions.splitlines()
    for n in range(1, 6):
        letter = next(l for l in answers.splitlines() if l.startswith(f"{n}. "))[3]
        start = next(i for i, l in enumerate(lines) if l.startswith(f"{n}. "))
        assert f"{letter}.  100 feet" in "\n".join(lines[start:start + 5])


@pytest.mark.parametrize("change", [{"citation": 99}, {"answer": 4}, {"answer": True}, {"options": ["100 feet", "Speed", "speed", "Fuel"]},
                                    {"options": ["100 feet", "Speed"]}, {"explanation": "It reads 250 feet."}, {"question": None}])
def test_an_unsafe_quiz_question_is_dropped(change):
    assert documents.valid_questions([quiz_item(1, **change), quiz_item(2)], RESULTS)[0]["source"]["id"] == 2
    assert len(documents.valid_questions([quiz_item(1, **change)], RESULTS)) == 0


def test_a_question_with_two_right_options_is_dropped(monkeypatch):
    fake_llm(monkeypatch, check=lambda quiz: [{"id": 1, "correct": ["A", "B"]}, *all_right(quiz)[1:2]])
    kept = documents.one_right_answer(documents.valid_questions([quiz_item(n) for n in (1, 2, 3)], RESULTS), {})
    assert [q["source"]["id"] for q in kept] == [2]        # 1 has two answers, 3 was not checked


def test_llm_failure_and_one_document_at_a_time(client, monkeypatch):
    def down(*a):
        raise documents.A.LLMFailure("timeout")
    monkeypatch.setattr(documents.A, "complete", down)
    assert client.post("/documents", json={"kind": "quiz", "topic": "altimeter"}).status_code == 503
    with documents.writing:
        assert client.post("/documents", json={"kind": "quiz", "topic": "altimeter"}).status_code == 429
    assert client.post("/documents", json={"kind": "quiz", "topic": "altimeter"}).status_code == 503   # free again after a failure
    assert client.post("/documents", json={"kind": "quiz", "topic": "   "}).status_code == 422


def test_study_notes_of_a_chat(client, monkeypatch):
    turns = [("What is \x01 lift?", turn("Lift acts upward.", [3])), ("hey", turn("Hi!", [], mode="chat")),
             ("Why is the sky blue?", turn("", [], mode="no_answer", no_answer={"kind": "question", "text": "-"})),
             ("Best pizza?", turn("", [], mode="no_answer", no_answer={"kind": "off_topic", "text": "-"}))]
    chat = {"title": "Forces", "turns": [{"message": m, "data": d} for m, d in turns]}
    monkeypatch.setattr(documents.conversations, "open_chat", lambda i, user: chat)
    text = words(documents.make("notes", LEARNER, conversation_id=uuid.uuid4())["file"].content)
    assert "Lift acts upward. [1]" in text and "Why is the sky blue?" in text
    assert "pizza" not in text and "Hi!" not in text
    chat["turns"] = chat["turns"][1:]
    assert client.post("/documents", json={"kind": "notes", "conversation_id": str(uuid.uuid4())}).status_code == 422
    assert client.post("/documents", json={"kind": "notes"}).status_code == 422


def test_text_typed_by_a_user_never_becomes_a_formula():
    book = docfiles.ExcelFile()
    book.table("T", [("Question", 40), ("At", 20)], [("=1+1\x02", datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc))])
    sheet = openpyxl.load_workbook(io.BytesIO(book.bytes()))["T"]
    assert sheet["A2"].value == "=1+1" and sheet["A2"].data_type != "f" and sheet["B2"].value == datetime(2026, 1, 2, 3, 4)


@pytest.fixture
def site(db, pg_test_dsn, monkeypatch):
    for module in (documents, documents.conversations):
        monkeypatch.setattr(module, "connection_string", lambda: pg_test_dsn)
    monkeypatch.setattr(analytics, "DSN", pg_test_dsn)
    monkeypatch.setattr(coverage, "DSN", pg_test_dsn)
    db.execute("DELETE FROM query_log")
    db.execute("""INSERT INTO query_log (asked_at, endpoint, query, outcome, latency_ms, result_count) VALUES
                  ('2026-12-01 10:00Z', 'chat', '=cmd()', 'no_answer', 2400, 0), ('2026-12-01 11:00Z', 'chat', 'b', 'answered', 1200, 5)""")
    db.commit()

    def client(role):
        token = auth.make_token({"id": 1, "email": "e@test", "role": role})
        return TestClient(app_module.app, headers={"Authorization": "Bearer " + token})
    return client


@pytest.mark.real_auth
def test_usage_report_numbers(site):
    r = site("admin").get("/admin/reports/usage?from=2026-12-01&to=2026-12-03")
    book = openpyxl.load_workbook(io.BytesIO(r.content))
    facts = {row[0]: row[1] for row in book["Summary"].iter_rows(min_row=3, max_col=2, values_only=True)}
    assert (facts["Questions asked"], facts["Share with no answer"], facts["Median time to answer (s)"]) == (2, 0.5, 1.8)
    assert book["Per day"].max_row == 4 and book["Per day"]._charts
    assert book["No answer"]["B2"].value == "=cmd()" and book["No answer"]["B2"].data_type != "f"
    assert site("admin").get("/admin/reports/usage?from=2026-12-03&to=2026-12-01").status_code == 422


@pytest.mark.real_auth
def test_files_are_kept_for_their_owner_only(site, db, monkeypatch):
    ids = [db.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, 'x', %s) RETURNING id",
                      (f"{uuid.uuid4()}@test", role)).fetchone()[0] for role in ("learner", "admin")]
    db.commit()

    def client(i):
        token = auth.make_token({"id": ids[i], "email": "e", "role": ("learner", "admin")[i]})
        return TestClient(app_module.app, headers={"Authorization": "Bearer " + token})
    learner, admin, nobody = client(0), client(1), TestClient(app_module.app)
    monkeypatch.setattr(documents, "MAX_FILES", 2)
    made = learner.post("/documents", json={"kind": "figures"})
    assert made.status_code == 201 and made.json()["filename"] == "All-handbook-figures.xlsx"
    path = "/documents/" + made.json()["id"]
    file = learner.get(path)
    assert openpyxl.load_workbook(io.BytesIO(file.content)).sheetnames == ["Figures"]
    assert 'filename="All-handbook-figures.xlsx"' in file.headers["content-disposition"]
    assert admin.get(path).status_code == admin.delete(path).status_code == 404 and nobody.get(path).status_code == 401
    assert admin.get("/documents").json()["documents"] == [] and nobody.post("/documents", json={"kind": "figures"}).status_code == 401
    for kind in ("usage", "handbooks"):
        assert learner.post("/documents", json={"kind": kind}).status_code == 403
        assert admin.post("/documents", json={"kind": kind}).status_code == 201
    assert learner.get("/admin/reports/usage?from=2026-12-01&to=2026-12-03").status_code == 403
    assert learner.delete(path).status_code == 200 and learner.get(path).status_code == 404
    for _ in range(3):
        learner.post("/documents", json={"kind": "figures"})
    assert len(learner.get("/documents").json()["documents"]) == 2 and len(admin.get("/documents").json()["documents"]) == 2


# ---- asking in the chat ----

def asked_for(monkeypatch, **answer):
    """The LLM reads the request as `answer`; returns the messages it was shown."""
    seen = []
    monkeypatch.setattr(documents.A, "complete", lambda messages, settings: seen.append(messages) or json.dumps(answer))
    return seen


def test_an_ordinary_question_does_not_ask_the_llm_about_files(client, monkeypatch):
    seen = asked_for(monkeypatch, kind="quiz", topic="x")
    assert documents.from_chat("What is lift?", [], LEARNER) is None and seen == []


def test_a_question_about_documents_is_not_a_request(client, monkeypatch):
    seen = asked_for(monkeypatch, kind="none", topic=None)
    assert documents.from_chat("What documents must be on board?", [], LEARNER) is None and len(seen) == 1


def test_a_file_asked_in_the_chat_comes_with_the_turn(client, monkeypatch):
    asked_for(monkeypatch, kind="figures", topic="altimeter")
    monkeypatch.setattr(documents, "keep", lambda file, kind, user: {"id": "x", "kind": kind, "title": file.title,
                                                                      "details": file.details})
    turn = client.post("/chat", json={"message": "excel list of the altimeter figures as pdf"}).json()
    assert turn["answer"]["mode"] == "document" and turn["document"]["title"] == "Figures: altimeter"
    assert "Save as" in turn["answer"]["sentences"][0]["text"] and turn["results"] == []


def test_another_format_is_only_mentioned_when_asked(client, monkeypatch):
    asked_for(monkeypatch, kind="figures", topic="altimeter")
    turn = documents.from_chat("excel document of the altimeter figures", [], LEARNER)
    assert "Save as" not in turn["answer"]["sentences"][0]["text"]


def test_a_missing_topic_is_asked_and_the_answer_is_understood(client, monkeypatch):
    asked_for(monkeypatch, kind="quiz", topic=None)
    question = documents.from_chat("make me a quiz", [], LEARNER)["answer"]["sentences"][0]["text"]
    assert question == "Which topic should the quiz cover?"
    seen = asked_for(monkeypatch, kind="figures", topic="flaps")
    assert documents.from_chat("wing flaps", [{"role": "assistant", "content": question}], LEARNER)["document"] and seen


def test_a_learner_or_a_failure_gets_a_reply_and_no_file(client, monkeypatch):
    asked_for(monkeypatch, kind="usage", topic=None, days=7)
    turn = documents.from_chat("usage report please", [], LEARNER)
    assert turn["answer"]["mode"] == "chat" and "Admin" in turn["answer"]["sentences"][0]["text"] and "document" not in turn

    def down(*a):
        raise documents.A.LLMFailure("timeout")
    monkeypatch.setattr(documents.A, "complete", down)
    assert documents.from_chat("make me a quiz", [], LEARNER) is None
