"""Good / bad rating of a chat answer (P7-53; FR-010, supervisor meeting of 13 Nov 2026).

save_rating(query_id, user_id, rating)   stores the rating of one answer by one user. Rating the same
                                         answer again replaces the first rating (FR-010: "it can be
                                         changed"); there is never more than one row per user and answer.
                                         Returns SAVED, UNKNOWN_ANSWER or UNKNOWN_USER.

The answer is identified by its query_log id, which POST /chat returns as query_id. Only chat answers
can be rated: a /search or /answer row has no answer shown with good / bad buttons.
bad_answers() / mark_handled(...)        the "Bad answers" list of the QA queue (migration 019).

Table: answer_ratings (db/migrations/012_answer_ratings.sql). The admin side reads it in
backend/analytics.py (counts and the list of bad responses, P7-43).
"""
import re
import sys
from pathlib import Path

import psycopg

from backend import dbpool

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
from migrate import connection_string  # noqa: E402

DSN = None   # None = the configured database; tests set their own

RATINGS = ("good", "bad")
SAVED = "saved"
UNKNOWN_ANSWER = "unknown_answer"
UNKNOWN_USER = "unknown_user"     # a valid token for an account deleted since the login


def _connect():
    return dbpool.connection(DSN or connection_string())


def save_rating(query_id, user_id, rating):
    if rating not in RATINGS:
        raise ValueError(f"rating must be one of {RATINGS}")
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM query_log WHERE id = %s AND endpoint = 'chat'", (query_id,))
        if cur.fetchone() is None:
            return UNKNOWN_ANSWER
        try:
            cur.execute("""INSERT INTO answer_ratings (query_id, user_id, rating) VALUES (%s, %s, %s)
                           ON CONFLICT (query_id, user_id)
                           DO UPDATE SET rating = EXCLUDED.rating, rated_at = now(),
                                         handled_at = NULL, handled_by = NULL""",
                        (query_id, user_id, rating))
        except psycopg.errors.ForeignKeyViolation:
            conn.rollback()
            return UNKNOWN_USER
    return SAVED


CITATION = re.compile(r"\s*\[[\d,\s]+\]")   # "... of lift. [748]": the ids mean nothing to the Admin


def bad_answers():
    """The answers rated bad that no Admin has handled yet, newest first (at most 200)."""
    with _connect() as conn:
        rows = conn.execute("""SELECT r.query_id, r.user_id, q.query, r.rated_at, f.id, f.figure_number, f.printed_page,
                                      (SELECT t.data -> 'answer' -> 'sentences' FROM conversation_turns t
                                       JOIN conversations c ON c.id = t.conversation_id AND c.user_id = r.user_id
                                       WHERE t.data ->> 'query_id' = r.query_id::text LIMIT 1)
                               FROM answer_ratings r
                               JOIN query_log q ON q.id = r.query_id
                               LEFT JOIN figures f ON f.id = q.main_figure_id
                               WHERE r.rating = 'bad' AND r.handled_at IS NULL
                               ORDER BY r.rated_at DESC, r.query_id DESC LIMIT 200""").fetchall()
    return [{"query_id": query_id, "user_id": user_id, "query": query, "rated_at": rated_at.isoformat(),
             "figure": {"id": fid, "number": number, "page": page} if fid else None,
             # None when the learner deleted the chat: the answer is only kept there.
             "answer": " ".join(CITATION.sub("", s["text"]) for s in sentences) if sentences else None}
            for query_id, user_id, query, rated_at, fid, number, page, sentences in rows]


def mark_handled(query_id, user_id, admin_id):
    """True if this bad rating was open and is now handled."""
    with _connect() as conn:
        cur = conn.execute("""UPDATE answer_ratings SET handled_at = now(), handled_by = %s
                              WHERE query_id = %s AND user_id = %s AND rating = 'bad' AND handled_at IS NULL""",
                           (admin_id, query_id, user_id))
        return cur.rowcount == 1
