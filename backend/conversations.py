"""Saved chats of the logged-in user (FR-009). Routes: /chats and /chats/{id}. Tables: migration 016.

POST /chat with a conversation_id calls begin() before the answer and save_turn() after it. Every query
filters on the user: a chat of somebody else is "not found", for an Admin too.
"""
import logging
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from backend import auth, dbpool
from backend.retrieval import TEXT_ID
from migrate import connection_string  # the folder is added to sys.path by backend.auth

router = APIRouter()
MAX_LISTED = 100
MAX_TITLE = 80


def connect(autocommit=False):
    return dbpool.connection(connection_string(), autocommit=autocommit)


def title_of(message):
    text = " ".join(message.replace("\x00", "").split()) or "Chat"
    return text if len(text) <= MAX_TITLE else text[:MAX_TITLE - 1].rstrip() + "…"


def begin(conversation_id, user_id, message):
    """Creates the chat if it is new. False if the id is a chat of another user."""
    with connect(autocommit=True) as conn:
        return conn.execute("""INSERT INTO conversations (id, user_id, title) VALUES (%s, %s, %s)
                               ON CONFLICT (id) DO UPDATE SET updated_at = now()
                               WHERE conversations.user_id = EXCLUDED.user_id RETURNING id""",
                            (conversation_id, user_id, title_of(message))).fetchone() is not None


def save_turn(conversation_id, message, turn):
    """True if saved. Never raises: the learner still gets the answer. Nothing is saved in a chat that was
    deleted while its answer was being written."""
    try:
        with connect(autocommit=True) as conn:
            return conn.execute("""INSERT INTO conversation_turns (conversation_id, message, data)
                                   SELECT id, %s, %s FROM conversations WHERE id = %s""",
                                (message, Jsonb(jsonable_encoder(turn)), conversation_id)).rowcount == 1
    except psycopg.Error as exc:
        logging.warning("chat turn not saved (%s)", type(exc).__name__)
        return False


@router.get("/chats")
def list_chats(user=Depends(auth.current_user)):
    with connect(autocommit=True) as conn:
        rows = conn.execute("""SELECT id, title, updated_at FROM conversations c
                               WHERE user_id = %s AND EXISTS (SELECT 1 FROM conversation_turns WHERE conversation_id = c.id)
                               ORDER BY updated_at DESC LIMIT %s""", (user["id"], MAX_LISTED)).fetchall()
    return {"chats": [dict(zip(("id", "title", "updated_at"), r)) for r in rows]}


@router.get("/chats/{conversation_id}")
def open_chat(conversation_id: UUID, user=Depends(auth.current_user)):
    with connect() as conn:
        chat = conn.execute("SELECT title FROM conversations WHERE id = %s AND user_id = %s",
                            (conversation_id, user["id"])).fetchone()
        if chat is None:
            raise HTTPException(status_code=404, detail="This chat no longer exists.")
        turns = conn.execute("""SELECT t.message, t.data, r.rating FROM conversation_turns t
                                LEFT JOIN answer_ratings r ON r.user_id = %s AND r.query_id = (t.data->>'query_id')::bigint
                                WHERE t.conversation_id = %s ORDER BY t.id""", (user["id"], conversation_id)).fetchall()
        # A figure removed since by an Admin (UC-04) must not come back through an old chat.
        ids = {r["id"] for _, data, _ in turns for r in data.get("results", [])}
        shown = {row[0] for row in conn.execute("""SELECT id FROM searchable_figures WHERE id = ANY(%(ids)s)
                                                   UNION SELECT %(text)s + id FROM searchable_chunks
                                                         WHERE %(text)s + id = ANY(%(ids)s)""",
                                                {"ids": list(ids), "text": TEXT_ID})}
    for _, data, rating in turns:
        data["results"] = [r for r in data.get("results", []) if r["id"] in shown]
        data["rating"] = rating
    return {"id": conversation_id, "title": chat[0], "turns": [{"message": m, "data": d} for m, d, _ in turns]}


@router.delete("/chats/{conversation_id}")
def delete_chat(conversation_id: UUID, user=Depends(auth.current_user)):
    with connect() as conn:
        if conn.execute("DELETE FROM conversations WHERE id = %s AND user_id = %s",
                        (conversation_id, user["id"])).rowcount == 0:
            raise HTTPException(status_code=404, detail="This chat no longer exists.")
    return {"status": "deleted"}
