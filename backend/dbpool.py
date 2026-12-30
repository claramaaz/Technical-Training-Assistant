"""Database connections that are kept open and used again (NFR-001).

Opening a connection takes several round trips (network, encryption, password). With the database on
this computer that is nothing; online, the application is in Denmark and Neon in Ohio, and one chat
answer opened about ten connections one after the other: 15 to 20 s, of which 2 to 3 s for the answer model.

    with dbpool.connection(dsn) as conn: ...                    # committed at the end, rolled back on an error
    with dbpool.connection(dsn, autocommit=True) as conn: ...   # one statement at a time: no BEGIN and COMMIT,
                                                                # so two round trips less

The pool is open only while the server runs (start() and stop() in backend/app.py), and only for its
own database. Any other call (tests, scripts) opens a connection and closes it, as before.
"""
import threading
import time
from contextlib import contextmanager

import psycopg
from pgvector.psycopg import register_vector
from psycopg.pq import TransactionStatus

MAX_IDLE = 5            # connections kept open while nobody uses them
CHECK_AFTER = 30        # seconds unused: ask the database if the connection still works
CLOSE_AFTER = 240       # seconds unused: open a new one (Neon goes to sleep after 5 minutes)

_lock = threading.Lock()
_dsn = None             # the database of the pool; None = no pool
_idle = []              # [(connection, time it was given back)], the last one used at the end


def start(dsn):
    global _dsn
    stop()
    with _lock:
        _dsn = dsn


def stop():
    global _dsn
    with _lock:
        _dsn = None
        connections = [conn for conn, _ in _idle]
        _idle.clear()
    for conn in connections:
        conn.close()


def _open(dsn):
    conn = psycopg.connect(dsn)
    try:
        register_vector(conn)
        conn.rollback()
    except BaseException:
        conn.close()
        raise
    return conn


def _works(conn, unused):
    if conn.closed or unused > CLOSE_AFTER:
        return False
    if unused > CHECK_AFTER:
        try:
            conn.execute("SELECT 1")
            conn.rollback()
        except psycopg.Error:
            return False
    return True


def _take(dsn):
    while True:
        with _lock:
            if not _idle:
                break
            conn, since = _idle.pop()
        if _works(conn, time.monotonic() - since):
            return conn
        conn.close()
    return _open(dsn)


def _give_back(conn, dsn):
    if not conn.closed and conn.info.transaction_status == TransactionStatus.IDLE:
        conn.autocommit = False
        with _lock:
            if _dsn == dsn and len(_idle) < MAX_IDLE:
                _idle.append((conn, time.monotonic()))
                return
    conn.close()


@contextmanager
def connection(dsn, autocommit=False, vector=False):
    """vector: register the pgvector type (always done for the connections of the pool)."""
    if dsn != _dsn:
        with psycopg.connect(dsn, autocommit=autocommit) as conn:
            if vector:
                register_vector(conn)
            yield conn
        return
    conn = _take(dsn)
    try:
        conn.autocommit = autocommit
        yield conn
        conn.commit()
    except BaseException:
        try:
            conn.rollback()
        except psycopg.Error:
            conn.close()
        raise
    finally:
        _give_back(conn, dsn)
