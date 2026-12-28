""""Bad answers" of the QA queue (FR-010, UC-04; migration 019). Temporary database, no real data."""
from psycopg.types.json import Jsonb

from backend import query_log, ratings


def make_users(db):
    ids = [db.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, 'x', %s) "
                      "ON CONFLICT (email) DO UPDATE SET role = EXCLUDED.role RETURNING id", (e, r)).fetchone()[0]
           for e, r in (("bad-learner@test.com", "learner"), ("bad-admin@test.com", "admin"))]
    db.commit()
    return ids


def asked(monkeypatch, pg_test_dsn, question):
    monkeypatch.setattr(query_log, "DSN", pg_test_dsn)
    monkeypatch.setattr(query_log, "ENABLED", True)
    monkeypatch.setattr(ratings, "DSN", pg_test_dsn)
    return query_log.log_query("chat", question, 10, found={"results": []}, answer_mode="llm")


def test_a_bad_answer_is_listed_until_an_admin_handles_it(db, pg_test_dsn, monkeypatch):
    learner, admin = make_users(db)
    query_id = asked(monkeypatch, pg_test_dsn, "why is this answer bad")
    ratings.save_rating(query_id, learner, "bad")
    assert [a["query"] for a in ratings.bad_answers()] == ["why is this answer bad"]
    assert ratings.mark_handled(query_id, learner, admin) is True
    assert ratings.bad_answers() == [] and ratings.mark_handled(query_id, learner, admin) is False
    ratings.save_rating(query_id, learner, "bad")          # rated again: open again
    assert len(ratings.bad_answers()) == 1


def test_the_admin_can_read_the_answer_of_the_saved_chat(db, pg_test_dsn, monkeypatch):
    learner, _admin = make_users(db)
    query_id = asked(monkeypatch, pg_test_dsn, "what is lift")
    ratings.save_rating(query_id, learner, "bad")
    assert ratings.bad_answers()[0]["answer"] is None          # no saved chat for this question
    chat_id = "00000000-0000-0000-0000-000000000019"
    db.execute("INSERT INTO conversations (id, user_id, title) VALUES (%s, %s, 'lift')", (chat_id, learner))
    data = {"query_id": query_id, "answer": {"sentences": [{"text": "Lift opposes weight. [748]"}]}}
    db.execute("INSERT INTO conversation_turns (conversation_id, message, data) VALUES (%s, 'what is lift', %s)",
               (chat_id, Jsonb(data)))
    db.commit()
    assert ratings.bad_answers()[0]["answer"] == "Lift opposes weight."


def test_a_good_answer_is_not_listed(db, pg_test_dsn, monkeypatch):
    learner, _admin = make_users(db)
    ratings.save_rating(asked(monkeypatch, pg_test_dsn, "fine"), learner, "good")
    assert ratings.bad_answers() == []
