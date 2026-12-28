"""Saved chats (FR-009) on a temporary database, with a fake chat_turn (skipped without PostgreSQL)."""
import uuid

import pytest
from fastapi.testclient import TestClient

from backend import app as app_module
from backend import auth, conversations, ratings

pytestmark = pytest.mark.real_auth


@pytest.fixture
def site(db, pg_test_dsn, monkeypatch):
    db.execute("DELETE FROM users")
    ids = [db.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, 'x', %s) RETURNING id", u).fetchone()[0]
           for u in (("mia@test.com", "learner"), ("boss@test.com", "admin"))]
    db.commit()
    monkeypatch.setattr(conversations, "connection_string", lambda: pg_test_dsn)
    monkeypatch.setattr(ratings, "DSN", pg_test_dsn)

    def turn(message, history, k):
        if message == "crash":
            raise RuntimeError
        if message == "delete me":
            db.execute("DELETE FROM conversations"), db.commit()
        return {"question": message, "answer": {"mode": "llm", "sentences": [{"text": "It is so.", "citations": [999]}],
                "fallback_reason": None}, "follow_ups": [], "results": [{"id": 999, "score": 0.9}], "reason": None}

    monkeypatch.setattr(app_module, "chat_turn", turn)

    def client(i):
        role = ("learner", "admin")[i]
        return TestClient(app_module.app, raise_server_exceptions=False,
                          headers={"Authorization": "Bearer " + auth.make_token({"id": ids[i], "email": "e", "role": role})})
    return client(0), client(1), db


def ask(client, message, chat=None):
    return client.post("/chat", json={"message": message, "conversation_id": chat})


def titles(client):
    return [c["title"] for c in client.get("/chats").json()["chats"]]


def test_chats_are_listed_last_used_first_and_reopened_in_order(site):
    mia, _, _ = site
    one, two = str(uuid.uuid4()), str(uuid.uuid4())
    assert ask(mia, "what is lift?", one).json()["saved"] is True
    ask(mia, "x" * 200, two)
    assert titles(mia) == ["x" * 79 + "…", "what is lift?"]
    ask(mia, "and drag?", one)
    assert titles(mia)[0] == "what is lift?"
    chat = mia.get(f"/chats/{one}").json()
    assert [t["message"] for t in chat["turns"]] == ["what is lift?", "and drag?"]
    assert chat["turns"][0]["data"]["answer"]["sentences"][0]["text"] == "It is so."


def test_nobody_else_can_list_open_continue_or_delete_a_chat(site):
    mia, admin, _ = site
    chat = str(uuid.uuid4())
    ask(mia, "private question", chat)
    assert titles(admin) == [] and admin.get(f"/chats/{chat}").status_code == 404
    assert ask(admin, "let me in", chat).status_code == 404 and admin.delete(f"/chats/{chat}").status_code == 404
    assert len(mia.get(f"/chats/{chat}").json()["turns"]) == 1


def test_delete(site):
    mia, _, db = site
    chat = str(uuid.uuid4())
    ask(mia, "what is lift?", chat)
    assert mia.delete(f"/chats/{chat}").status_code == 200 and titles(mia) == []
    assert mia.get(f"/chats/{chat}").status_code == mia.delete(f"/chats/{chat}").status_code == 404
    assert db.execute("SELECT count(*) FROM conversation_turns").fetchone()[0] == 0


def test_a_failed_question_leaves_no_empty_chat_and_a_deleted_chat_does_not_come_back(site):
    mia, _, _ = site
    assert ask(mia, "crash", str(uuid.uuid4())).status_code == 500 and titles(mia) == []
    assert ask(mia, "delete me", str(uuid.uuid4())).json()["saved"] is False and titles(mia) == []


def test_a_figure_that_is_not_searchable_any_more_is_left_out(site):
    mia, _, _ = site
    chat = str(uuid.uuid4())
    assert ask(mia, "what is lift?", chat).json()["results"]
    assert mia.get(f"/chats/{chat}").json()["turns"][0]["data"]["results"] == []      # 999 is not in the database


def test_the_saved_rating_comes_back(site, monkeypatch):
    mia, _, db = site
    query_id = db.execute("""INSERT INTO query_log (endpoint, query, outcome, latency_ms, result_count)
                             VALUES ('chat', 'q', 'answered', 1, 1) RETURNING id""").fetchone()[0]
    db.commit()
    monkeypatch.setattr(app_module, "log_query", lambda *a, **k: query_id)
    chat = str(uuid.uuid4())
    ask(mia, "what is lift?", chat)
    mia.post("/ratings", json={"query_id": query_id, "rating": "good"})
    assert mia.get(f"/chats/{chat}").json()["turns"][0]["data"]["rating"] == "good"


def test_without_a_conversation_id_nothing_is_saved_and_login_is_needed(site):
    mia, _, _ = site
    assert "saved" not in ask(mia, "what is lift?").json() and titles(mia) == []
    assert TestClient(app_module.app).get("/chats").status_code == 401
    assert mia.get("/chats/not-an-id").status_code == 422
