"""The connection pool (backend/dbpool.py): connections are used again, and a broken one is never given out."""
import psycopg
import pytest

from backend import dbpool


@pytest.fixture
def pool(pg_test_dsn):
    with psycopg.connect(pg_test_dsn) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    dbpool.start(pg_test_dsn)
    yield pg_test_dsn
    dbpool.stop()


def pid(dsn, **options):
    with dbpool.connection(dsn, **options) as conn:
        return conn.execute("SELECT pg_backend_pid()").fetchone()[0]


def test_connection_is_used_again(pool):
    assert pid(pool) == pid(pool, autocommit=True) == pid(pool, vector=True)


def test_two_at_the_same_time_are_different(pool):
    with dbpool.connection(pool) as conn:
        assert conn.info.backend_pid != pid(pool)


def test_without_pool_every_call_opens_its_own(pg_test_dsn):
    dbpool.stop()
    with dbpool.connection(pg_test_dsn) as conn:
        pass
    assert conn.closed


def test_other_database_does_not_use_the_pool(pool):
    with dbpool.connection(pool + " application_name=other") as conn:
        pass
    assert conn.closed


def test_commit_and_rollback(pool):
    with dbpool.connection(pool) as conn:
        conn.execute("CREATE TABLE dbpool_test (n int)")
    try:
        with pytest.raises(ValueError):
            with dbpool.connection(pool) as conn:
                conn.execute("INSERT INTO dbpool_test VALUES (1)")
                raise ValueError
        with dbpool.connection(pool, autocommit=True) as conn:
            conn.execute("INSERT INTO dbpool_test VALUES (2)")
        with psycopg.connect(pool) as other:      # another connection sees only what was committed
            assert other.execute("SELECT n FROM dbpool_test").fetchall() == [(2,)]
    finally:
        with dbpool.connection(pool) as conn:
            conn.execute("DROP TABLE dbpool_test")


def test_sql_error_leaves_a_clean_connection(pool):
    first = pid(pool)
    with pytest.raises(psycopg.Error):
        with dbpool.connection(pool) as conn:
            conn.execute("SELECT * FROM no_such_table")
    assert pid(pool) == first


@pytest.mark.parametrize("unused", [dbpool.CHECK_AFTER + 1, dbpool.CLOSE_AFTER + 1])
def test_connection_cut_by_the_database_is_replaced(pool, monkeypatch, unused):
    """Neon closes the connections when it goes to sleep."""
    first = pid(pool)
    with psycopg.connect(pool, autocommit=True) as other:
        other.execute("SELECT pg_terminate_backend(%s)", (first,))
    now = dbpool.time.monotonic()
    monkeypatch.setattr(dbpool.time, "monotonic", lambda: now + unused)
    assert pid(pool) != first


def test_stop_closes_the_connections(pool):
    with dbpool.connection(pool) as conn:
        pass
    assert not conn.closed
    dbpool.stop()
    assert conn.closed
