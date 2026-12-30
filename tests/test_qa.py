"""Tests for the QA queue: review and correct figures (UC-04, FR-003, migration 014), written from the
use case: filter by reason, handbook and status (step 1); figure, caption, page, paragraph and the
question that triggered the report (step 2); confirm, correct caption / page / reference / tag, remove
(step 4); who and when, item resolved (step 5); search content updated (step 6); A1 note, A2 removed
figure excluded from search, kept and restorable.

Database tests use the made-up handbook of tests/test_load_db.py (figures 1-1, 1-2 marked needs_review,
2-1) and are skipped if PostgreSQL is not running. Re-embedding is replaced by a fake (no model).
Run:   python -m pytest -q tests/test_qa.py
"""
import pytest
from fastapi.testclient import TestClient

import load_db
from backend import auth, embedding, flags, qa, query_log
from backend.app import app
from test_load_db import HID, MODEL, make_handbook

client = TestClient(app)


def headers(role, uid=2):
    return {"Authorization": f"Bearer {auth.make_token({'id': uid, 'email': f'{role}@test.com', 'role': role})}"}


# --- routes, with backend/qa.py replaced by fakes ---------------------------------------------------

@pytest.mark.real_auth
@pytest.mark.parametrize("method, path", [("get", "/admin/qa"), ("get", "/admin/figures/5"),
                                          ("post", "/admin/figures/5/review"), ("get", "/admin/figures/5/image")])
def test_learner_cannot_use_the_qa_routes(monkeypatch, method, path):
    for name in ("queue", "figure_detail", "review", "file_for"):
        monkeypatch.setattr(qa, name, lambda *a, **k: pytest.fail("must not be called"))
    r = getattr(client, method)(path, headers=headers("learner"), **({"json": {"action": "confirm"}} if method == "post" else {}))
    assert r.status_code == 403


@pytest.mark.real_auth
def test_review_route_passes_the_fields_and_the_admin(monkeypatch):
    calls = []
    monkeypatch.setattr(qa, "review", lambda fid, uid, action, fields, note: calls.append((fid, uid, action, fields, note)) or {"id": fid})
    r = client.post("/admin/figures/5/review", headers=headers("admin", 7),
                    json={"action": "correct", "caption": "Figure 1-1. New.", "pdf_page": 4, "note": "checked"})
    assert r.status_code == 200
    assert calls == [(5, 7, "correct", {"caption": "Figure 1-1. New.", "pdf_page": 4}, "checked")]


@pytest.mark.real_auth
@pytest.mark.parametrize("body", [{}, {"action": "delete"}, {"action": "correct", "pdf_page": 0}])
def test_bad_review_is_422(monkeypatch, body):
    monkeypatch.setattr(qa, "review", lambda *a: pytest.fail("must not be called"))
    assert client.post("/admin/figures/5/review", headers=headers("admin"), json=body).status_code == 422


@pytest.mark.real_auth
def test_embedding_failure_is_503(monkeypatch):
    def fail(*a):
        raise embedding.EmbeddingError("quota")
    monkeypatch.setattr(qa, "review", fail)
    r = client.post("/admin/figures/5/review", headers=headers("admin"), json={"action": "correct", "caption": "x"})
    assert r.status_code == 503 and "nothing was saved" in r.json()["detail"]


@pytest.mark.real_auth
def test_unknown_image_kind_is_422(monkeypatch):
    assert client.get("/admin/figures/5/secret", headers=headers("admin")).status_code == 422


# --- database --------------------------------------------------------------------------------------

@pytest.fixture
def qa_db(db, pg_test_dsn, tmp_path, monkeypatch):
    make_handbook(tmp_path)
    load_db.load(db, load_db.read_sources(HID, MODEL, tmp_path))
    ids = [db.execute("INSERT INTO users (email, password_hash, role) VALUES (%s, 'x', %s) "
                      "ON CONFLICT (email) DO UPDATE SET role = EXCLUDED.role RETURNING id", (e, r)).fetchone()[0]
           for e, r in (("qa-learner@test.com", "learner"), ("qa-admin@test.com", "admin"))]
    db.execute("DELETE FROM figure_flags")
    db.commit()
    for module in (qa, flags):
        monkeypatch.setattr(module, "DSN", pg_test_dsn)
    reembedded = []
    monkeypatch.setattr(qa, "reembed", lambda conn, fid: reembedded.append(fid) or 1)
    monkeypatch.setattr(qa, "_refresh_search", lambda: None)
    figures = dict(db.execute("SELECT figure_number, id FROM figures").fetchall())
    return db, figures, ids[0], ids[1], reembedded


def numbers(result):
    return [i["figure_number"] for i in result["items"]]


def searchable(db, fid):
    db.commit()
    return db.execute("SELECT 1 FROM searchable_figures WHERE id = %s", (fid,)).fetchone() is not None


def test_queue_lists_reported_and_extraction_figures_once_each(qa_db):
    db, f, learner, admin, _ = qa_db
    flags.save_flag(f["2-1"], learner, "charts", "wrong chart")
    flags.save_flag(f["2-1"], learner, "maps")
    result = qa.queue()
    assert numbers(result) == ["2-1", "1-2"]                     # reported first, then the extractor's
    first = result["items"][0]
    assert first["open_reports"] == 2 and first["reasons"] == ["reported"]
    assert result["items"][1]["reasons"] == ["extraction"]
    assert result["counts"] == {"open": 2, "resolved": 0, "removed": 0, "descriptions": 0}
    assert numbers(qa.queue(reason="reported")) == ["2-1"]
    assert numbers(qa.queue(reason="extraction")) == ["1-2"]
    assert numbers(qa.queue(handbook="OTHER")) == []
    assert result["handbooks"] == [{"id": HID, "title": "Test Handbook"}]


def test_detail_shows_paragraphs_and_the_questions_that_triggered_the_reports(qa_db):
    db, f, learner, admin, _ = qa_db
    flags.save_flag(f["1-1"], learner, "airspace", "not airspace")
    d = qa.figure_detail(f["1-1"])
    assert d["caption"] == "Figure 1-1. Airspace." and d["printed_page"] == "1-1"
    assert [p["text"] for p in d["paragraphs"]] == ["Airspace is shown in [Figure 1-1].", "See Figure 1-1 again."]
    assert [(r["query"], r["reason"], r["reported_by"]) for r in d["reports"]] == [("airspace", "not airspace", "qa-learner@test.com")]
    assert d["image_url"] == f"/admin/figures/{f['1-1']}/image" and d["history"] == []


def test_confirm_closes_the_reports_and_clears_needs_review(qa_db):
    db, f, learner, admin, reembedded = qa_db
    flags.save_flag(f["1-2"], learner, "airways")
    d = qa.review(f["1-2"], admin, "confirm", note="matches the page")
    assert d["needs_review"] is False and d["open_reports"] == 0 and d["reports"] == []
    assert [(h["action"], h["by"], h["note"]) for h in d["history"]] == [("confirmed", "qa-admin@test.com", "matches the page")]
    assert numbers(qa.queue()) == [] and numbers(qa.queue(status="resolved")) == ["1-2"]
    db.commit()
    assert db.execute("SELECT resolution, resolved_by FROM figure_flags").fetchall() == [("dismissed", admin)]
    assert reembedded == []                                      # nothing to re-embed


def test_correct_caption_page_paragraph_and_tag_updates_search_and_records_old_and_new(qa_db):
    db, f, learner, admin, reembedded = qa_db
    flags.save_flag(f["1-1"], learner, "airspace")
    d = qa.review(f["1-1"], admin, "correct", {"caption": "Figure 1-9. Airspace classes.", "figure_number": "1-9",
                                               "printed_page": "1-2", "pdf_page": 4,
                                               "passage": "Airspace classes are shown in Figure 1-9."})
    assert (d["caption"], d["figure_number"], d["printed_page"], d["pdf_page"]) == \
        ("Figure 1-9. Airspace classes.", "1-9", "1-2", 4)
    assert d["paragraphs"][0]["text"] == "Airspace classes are shown in Figure 1-9."
    [h] = d["history"]
    assert h["action"] == "corrected" and h["changes"]["caption"] == ["Figure 1-1. Airspace.", "Figure 1-9. Airspace classes."]
    assert h["changes"]["pdf_page"] == [3, 4]
    db.commit()
    text, chapter = db.execute("SELECT search_text, chapter FROM figures WHERE id = %s", (f["1-1"],)).fetchone()
    assert "Airspace classes" in text and "Figure 1-1. Airspace." not in text and chapter == "1"
    assert reembedded == [f["1-1"]]                              # UC-04 step 6
    assert db.execute("SELECT text FROM searchable_figure_refs WHERE figure_id = %s AND position = 0",
                      (f["1-1"],)).fetchone()[0] == "Airspace classes are shown in Figure 1-9."
    assert db.execute("SELECT resolution FROM figure_flags").fetchone()[0] == "corrected"


@pytest.mark.parametrize("fields, status", [
    ({}, 422), ({"caption": "Figure 1-1. Airspace."}, 422),      # nothing changes
    ({"caption": "   "}, 422), ({"figure_number": "one"}, 422), ({"pdf_page": 99}, 422),
    ({"figure_number": "2-1"}, 409),                             # already used in the handbook
])
def test_bad_corrections_are_refused_and_nothing_is_saved(qa_db, fields, status):
    db, f, learner, admin, reembedded = qa_db
    with pytest.raises(qa.QAError) as error:
        qa.review(f["1-1"], admin, "correct", fields)
    assert error.value.args[1] == status
    db.commit()
    assert db.execute("SELECT caption, figure_number FROM figures WHERE id = %s", (f["1-1"],)).fetchone() == \
        ("Figure 1-1. Airspace.", "1-1")
    assert db.execute("SELECT count(*) FROM figure_reviews").fetchone()[0] == 0


def test_failed_embedding_saves_nothing(qa_db, monkeypatch):
    db, f, learner, admin, _ = qa_db
    flags.save_flag(f["1-1"], learner, "airspace")

    def fail(conn, fid):
        raise embedding.EmbeddingError("quota")
    monkeypatch.setattr(qa, "reembed", fail)
    with pytest.raises(embedding.EmbeddingError):
        qa.review(f["1-1"], admin, "correct", {"caption": "Figure 1-1. Changed."})
    db.commit()
    assert db.execute("SELECT caption FROM figures WHERE id = %s", (f["1-1"],)).fetchone()[0] == "Figure 1-1. Airspace."
    assert db.execute("SELECT status FROM figure_flags").fetchone()[0] == "open"
    assert db.execute("SELECT count(*) FROM figure_reviews").fetchone()[0] == 0


def test_remove_hides_from_search_keeps_the_record_and_restore_brings_it_back(qa_db):
    db, f, learner, admin, _ = qa_db
    flags.save_flag(f["2-1"], learner, "charts")
    d = qa.review(f["2-1"], admin, "remove", note="not a figure")
    assert d["hidden"] is True and not searchable(db, f["2-1"])            # A2: excluded from search
    assert db.execute("SELECT count(*) FROM searchable_figure_refs WHERE figure_id = %s", (f["2-1"],)).fetchone()[0] == 0
    assert numbers(qa.queue(status="removed")) == ["2-1"] and "2-1" not in numbers(qa.queue())
    with pytest.raises(qa.QAError):
        qa.review(f["2-1"], admin, "confirm")                              # restore first
    d = qa.review(f["2-1"], admin, "restore")
    assert d["hidden"] is False and searchable(db, f["2-1"])
    assert [h["action"] for h in d["history"]] == ["restored", "removed"]
    with pytest.raises(qa.QAError):
        qa.review(f["2-1"], admin, "restore")                              # not removed any more


def test_note_keeps_the_item_open(qa_db):
    db, f, learner, admin, _ = qa_db
    d = qa.review(f["1-2"], admin, "note", note="ask Clara about the crop")
    assert d["history"][0]["action"] == "note" and d["needs_review"] is True
    assert "1-2" in numbers(qa.queue())
    assert qa.queue()["items"][0]["last_action"]["action"] == "note"
    with pytest.raises(qa.QAError):
        qa.review(f["1-2"], admin, "note", note="   ")


def test_unknown_figure_or_action(qa_db):
    db, f, learner, admin, _ = qa_db
    with pytest.raises(qa.QAError) as error:
        qa.review(987654, admin, "confirm")
    assert error.value.args[1] == 404
    with pytest.raises(qa.QAError):
        qa.queue(status="deleted")


def test_image_files_of_any_figure_stay_inside_the_image_folder(qa_db, tmp_path, monkeypatch):
    db, f, learner, admin, _ = qa_db
    root = tmp_path / "images"
    (root / HID / "figures").mkdir(parents=True)
    (root / HID / "figures" / "1-1.png").write_bytes(b"png")
    monkeypatch.setattr(qa, "IMAGE_ROOT", root)
    assert qa.file_for(f["1-1"], "image") == (root / HID / "figures" / "1-1.png").resolve()
    db.execute("UPDATE figures SET image_path = '../../etc/passwd' WHERE id = %s", (f["2-1"],))
    db.commit()
    assert qa.file_for(f["2-1"], "image") is None


# --- low search confidence (FR-003, migration 015) --------------------------------------------------

def ask(monkeypatch, pg_test_dsn, figure_id, confidence="low"):
    monkeypatch.setattr(query_log, "DSN", pg_test_dsn)
    monkeypatch.setattr(query_log, "ENABLED", True)
    found = {"results": [{"id": figure_id, "score": 0.65}], "confidence": confidence}
    assert query_log.log_query("search", "weak question", 10, found=found)


def test_low_confidence_figure_enters_the_queue_until_an_admin_acts(qa_db, pg_test_dsn, monkeypatch):
    db, figures, _learner, admin, _ = qa_db
    ask(monkeypatch, pg_test_dsn, figures["2-1"])
    result = qa.queue("open", "low_confidence")
    assert numbers(result) == ["2-1"]
    assert result["items"][0]["reasons"] == ["low_confidence"] and result["items"][0]["low_confidence_count"] == 1
    assert qa.figure_detail(figures["2-1"])["low_confidence_queries"][0]["query"] == "weak question"
    qa.review(figures["2-1"], admin, "confirm")
    assert numbers(qa.queue("open", "low_confidence")) == []
    assert "2-1" in numbers(qa.queue("resolved", "low_confidence"))
    ask(monkeypatch, pg_test_dsn, figures["2-1"])          # asked again after the decision: open again
    assert numbers(qa.queue("open", "low_confidence")) == ["2-1"]


def test_a_confident_answer_is_not_recorded(qa_db, pg_test_dsn, monkeypatch):
    _db, figures, *_ = qa_db
    ask(monkeypatch, pg_test_dsn, figures["2-1"], confidence="high")
    assert numbers(qa.queue("open", "low_confidence")) == []


def test_a_description_is_used_only_after_an_admin_approved_it(qa_db, pg_test_dsn):
    from backend import retrieval
    from backend.answer import passage_text
    from describe_figures import load
    db, f, _learner, admin, reembedded = qa_db
    made = [{"figure_number": n, "description": "Five lights.", "model": "m", "prompt": "p"} for n in ("1-1", "2-1", "9-9")]
    assert load(db, HID, made) == 2                                   # 9-9 is not a figure of the handbook
    db.commit()
    shown = lambda n: retrieval.load_index_from(pg_test_dsn).documents[f[n]]  # noqa: E731
    assert numbers(qa.queue(status="descriptions")) == ["1-1", "2-1"] and shown("1-1")["description"] == ""

    d = qa.review(f["1-1"], admin, "approve_description", {"description": "Four  lights."})
    assert d["description"] == {"text": "Four lights.", "status": "approved", "model": "m"}
    assert d["history"][0]["action"] == "description_approved"
    assert d["history"][0]["changes"] == {"description": ["Five lights.", "Four lights."]}
    assert passage_text(shown("1-1")).endswith("What the figure shows: Four lights.")
    assert qa.review(f["2-1"], admin, "reject_description")["description"]["status"] == "rejected"
    assert shown("2-1")["description"] == "" and numbers(qa.queue(status="descriptions")) == []
    assert numbers(qa.queue(status="resolved")) == []                 # the figure itself was not reviewed

    assert load(db, HID, made) == 0                                   # a person's decision is never replaced
    db.commit()
    assert shown("1-1")["description"] == "Four lights."
    with pytest.raises(qa.QAError, match="no description"):
        qa.review(f["1-2"], admin, "approve_description")
