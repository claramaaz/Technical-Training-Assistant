"""Re-ingest of a loaded handbook (UC-01 A5; FR-001, UC-04, BR-003).

Small made-up figures and vectors, the temporary database of conftest.py (skipped if PostgreSQL is
not running) and temporary folders: no PDF is extracted and no embedding model or API is called.
"""
import io
import subprocess

import numpy as np
import psycopg
import pytest
from fastapi.testclient import TestClient
from pgvector.psycopg import register_vector

import load_db
import reingest
from backend import auth, embedding, ingest_jobs
from backend.app import app

client = TestClient(app)
HB = "TEST-RE-1"
PDF = b"%PDF-1.7\n new edition \n%%EOF\n"


def figure(number, caption):
    return {"figure_number": number, "caption": caption, "pdf_page": 1, "printed_page": "1-1", "status": "bound",
            "referencing_paragraphs": [{"pdf_page": 1, "printed_page": "1-1", "text": f"See figure {number}."}]}


def sources(captions, licence="public domain"):
    """What load_db.read_sources returns, for figures {number: caption}."""
    figures = [figure(n, c) for n, c in captions.items()]
    return {
        "document": {"id": HB, "title": "Test", "source_url": "https://x.y/t.pdf", "licence": licence,
                     "retrieved_at": "2026-12-01", "sha256": None, "bytes": None, "pdf_pages": 1,
                     "embedding_model": embedding.LOCAL_MODEL},
        "pages": [(1, "1-1")], "figures": figures, "chunks": [],
        "figure_vectors": np.ones((len(figures), 384), dtype=np.float32), "chunk_vectors": [],
        "search_texts": [f["caption"] for f in figures],
        "image_keys": [f"{HB}/figures/{f['figure_number']}.png" for f in figures],
    }


@pytest.fixture
def loaded(db, pg_test_dsn):
    """A handbook with figures 1-1 and 1-2 already loaded. Returns an autocommit connection."""
    db.execute("DELETE FROM documents WHERE id = %s", (HB,))
    db.execute("DELETE FROM ingestion_jobs WHERE document_id = %s", (HB,))
    db.commit()
    with psycopg.connect(pg_test_dsn, autocommit=True) as conn:
        register_vector(conn)
        load_db.load(conn, sources({"1-1": "old one", "1-2": "old two"}))
        yield conn
        conn.execute("DELETE FROM documents WHERE id = %s", (HB,))
        conn.execute("DELETE FROM ingestion_jobs WHERE document_id = %s", (HB,))


def stored(conn):
    return conn.execute("""SELECT figure_number, caption, hidden FROM figures WHERE document_id = %s
                           ORDER BY figure_number""", (HB,)).fetchall()


def review(conn, number, action, changes="null"):
    conn.execute("""INSERT INTO figure_reviews (figure_id, action, changes)
                    SELECT id, %s, %s::jsonb FROM figures WHERE document_id = %s AND figure_number = %s""",
                 (action, changes, HB, number))


def test_new_edition_updates_adds_and_hides_without_deleting(loaded):
    ids = dict(loaded.execute("SELECT figure_number, id FROM figures WHERE document_id = %s", (HB,)).fetchall())
    counts = reingest.replace_rows(loaded, HB, sources({"1-1": "new one", "1-3": "new three"}))
    assert counts == {"updated": 1, "added": 1, "corrected_kept": 0, "hidden": 1}
    assert stored(loaded) == [("1-1", "new one", False), ("1-2", "old two", True), ("1-3", "new three", False)]
    # the same row is updated, so learner reports and the review history stay attached to it
    assert loaded.execute("SELECT id FROM figures WHERE document_id = %s AND figure_number = '1-1'",
                          (HB,)).fetchone()[0] == ids["1-1"]


def test_admin_corrections_and_removals_are_kept(loaded):
    loaded.execute("UPDATE figures SET caption = 'fixed by admin', figure_number = '1-9' WHERE figure_number = '1-1' "
                   "AND document_id = %s", (HB,))
    review(loaded, "1-9", "corrected", '{"figure_number": ["1-1", "1-9"]}')
    loaded.execute("UPDATE figures SET hidden = true WHERE figure_number = '1-2' AND document_id = %s", (HB,))
    counts = reingest.replace_rows(loaded, HB, sources({"1-1": "new one", "1-2": "new two"}))
    assert counts["corrected_kept"] == 1
    assert stored(loaded) == [("1-2", "new two", True), ("1-9", "fixed by admin", False)]


def test_a_database_error_keeps_every_old_row(loaded):
    broken = sources({"1-1": "new one"})
    broken["figure_vectors"] = np.ones((1, 7), dtype=np.float32)       # wrong size: the UPDATE fails
    with pytest.raises(psycopg.Error):
        reingest.replace_rows(loaded, HB, broken)
    assert stored(loaded) == [("1-1", "old one", False), ("1-2", "old two", False)]
    assert loaded.execute("SELECT count(*) FROM pages WHERE document_id = %s", (HB,)).fetchone()[0] == 1


def test_api_model_vectors_are_replaced_with_the_figures(loaded):
    """The live search uses the Gemini vectors (figure_text_embeddings): a re-ingest must write them."""
    reingest.replace_rows(loaded, HB, sources({"1-1": "new one", "1-3": "new three"}),
                          model="gemini-embedding-001", api_vectors=np.ones((2, 768), dtype=np.float32))
    rows = loaded.execute("""SELECT f.figure_number, e.model FROM figure_text_embeddings e
                             JOIN figures f ON f.id = e.figure_id WHERE f.document_id = %s
                             ORDER BY f.figure_number""", (HB,)).fetchall()
    assert rows == [("1-1", "gemini-embedding-001"), ("1-3", "gemini-embedding-001")]


# ---- the files ----

def make_files(root, handbook_id, text):
    (root / "data" / "extracted" / handbook_id / "figures").mkdir(parents=True)
    (root / "data" / "extracted" / handbook_id / "figures" / f"{text}.png").write_text(text)
    (root / "data" / "raw").mkdir(exist_ok=True)
    (root / "data" / "raw" / f"{handbook_id}.pdf").write_text(text)


def read(root, *parts):
    return root.joinpath("data", *parts).read_text()


def test_swap_keeps_the_old_files_and_undo_puts_them_back(tmp_path):
    make_files(tmp_path, HB, "old")
    make_files(tmp_path, reingest.staging_id(HB), "new")
    undo = reingest.swap_files(HB, tmp_path, stamp="t")
    assert read(tmp_path, "raw", f"{HB}.pdf") == "new" and read(tmp_path, "raw", f"{HB}.old-t.pdf") == "old"
    undo()
    assert read(tmp_path, "raw", f"{HB}.pdf") == "old"
    assert read(tmp_path, "extracted", HB, "figures", "old.png") == "old"


def test_old_image_without_a_new_file_is_copied_for_restore(tmp_path):
    make_files(tmp_path, HB, "old")
    make_files(tmp_path, reingest.staging_id(HB), "new")
    reingest.keep_old_images(HB, tmp_path)
    assert read(tmp_path, "extracted", reingest.staging_id(HB), "figures", "old.png") == "old"


def test_embedding_failure_changes_nothing(monkeypatch):
    monkeypatch.setattr(reingest, "read_staged", lambda hid, root: sources({"1-1": "new one"}))
    monkeypatch.setattr(reingest, "render_staged", lambda *a: None)
    monkeypatch.setattr(reingest, "swap_files", lambda *a: pytest.fail("files moved"))

    def no_quota(*a):
        raise embedding.EmbeddingError("embedding API failed: HTTP 429")
    with pytest.raises(embedding.EmbeddingError):
        reingest.reingest(HB, connect=lambda: pytest.fail("database opened"), model="gemini-embedding-001",
                          api=no_quota)


# ---- the upload (cancel or re-ingest) ----

@pytest.fixture
def jobs(loaded, pg_test_dsn, monkeypatch):
    monkeypatch.setattr(ingest_jobs, "DSN", pg_test_dsn)
    monkeypatch.setenv("EMBEDDING_MODEL", embedding.LOCAL_MODEL)
    return loaded


def upload(raw_dir, **kw):
    return ingest_jobs.save_upload(io.BytesIO(PDF), HB.lower(), "New edition", "https://x.y/t.pdf",
                                   "public domain", "2026-12-01", None, raw_dir=raw_dir, **kw)


def test_loaded_handbook_is_refused_with_the_warning_and_nothing_stored(jobs, tmp_path):
    review(jobs, "1-1", "corrected")
    with pytest.raises(ingest_jobs.UploadError) as err:
        upload(tmp_path)
    assert err.value.args[1] == 409 and "nothing was changed" in err.value.args[0]
    assert err.value.extra == {"code": "already_loaded", "corrected_figures": 1, "removed_figures": 0}
    assert list(tmp_path.iterdir()) == []


def test_reingest_writes_only_staging_files_and_runs_the_replace_step(jobs, tmp_path):
    job_id = upload(tmp_path, reingest=True)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"{HB}.reingest.meta.json", f"{HB}.reingest.pdf"]
    ran = []
    fake = lambda cmd, **kw: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0, "ok", "")
    assert ingest_jobs.run_job(job_id, run=fake) is True
    assert len(ran) == 6 and ran[0][-1] == f"data/raw/{HB}.reingest.pdf"
    assert ran[-1][1:] == ["ingestion/reingest.py", HB]      # the stored id, not the typed lower-case one


def test_reingest_is_refused_while_a_job_is_running(jobs, tmp_path):
    upload(tmp_path, reingest=True)
    with pytest.raises(ingest_jobs.UploadError, match="being loaded"):
        upload(tmp_path, reingest=True)


def test_route_returns_the_code_for_the_frontend(monkeypatch):
    def refuse(*_a, **_kw):
        raise ingest_jobs.UploadError("X is already loaded", 409, code="already_loaded", corrected_figures=2)
    monkeypatch.setattr(ingest_jobs, "save_upload", refuse)
    app.dependency_overrides[auth.current_user] = lambda: {"id": 7, "email": "admin@test", "role": "admin"}
    r = client.post("/admin/documents", files={"file": ("h.pdf", PDF, "application/pdf")},
                    data={"id": HB, "title": "t", "source_url": "https://x.y/t.pdf", "licence": "pd"})
    assert r.status_code == 409
    assert r.json() == {"detail": "X is already loaded", "code": "already_loaded", "corrected_figures": 2}
