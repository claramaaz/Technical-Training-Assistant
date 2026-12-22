"""Tests for the coverage map (FR-006, UC-08): "for each chapter the system shows pages processed,
figures extracted, figures with a bound caption and figures flagged", and step 4 "open a chapter to see
its figures". Uses the made-up handbook of tests/test_load_db.py in the temporary database (skipped if
PostgreSQL is not running): 2 front-matter pages, chapter 1 = 2 pages and figures 1-1, 1-2 (1-2 marked
needs_review), chapter 2 = 1 page and figure 2-1.   Run:   python -m pytest -q tests/test_coverage.py
"""
import pytest
from fastapi.testclient import TestClient

import load_db
from backend import auth, coverage, flags
from backend.app import app
from test_load_db import HID, MODEL, make_handbook

client = TestClient(app)


def headers(role):
    return {"Authorization": f"Bearer {auth.make_token({'id': 2, 'email': f'{role}@test.com', 'role': role})}"}


@pytest.mark.parametrize("chapter, label", [("", "Front matter"), ("4", "Chapter 4"), ("A", "Appendix A"),
                                            ("G", "Glossary"), ("I", "Index"), ("AB", "Section AB")])
def test_chapter_labels(chapter, label):
    assert coverage.chapter_label(chapter) == label


@pytest.mark.real_auth
@pytest.mark.parametrize("path", ["/admin/coverage", f"/admin/coverage/{HID}/chapters/1"])
def test_learner_cannot_read_the_coverage(monkeypatch, path):
    monkeypatch.setattr(coverage, "summary", lambda: pytest.fail("must not be read"))
    monkeypatch.setattr(coverage, "chapter_figures", lambda *a: pytest.fail("must not be read"))
    assert client.get(path, headers=headers("learner")).status_code == 403


@pytest.mark.real_auth
def test_unknown_chapter_is_404(monkeypatch):
    monkeypatch.setattr(coverage, "chapter_figures", lambda *a: None)
    assert client.get(f"/admin/coverage/{HID}/chapters/9", headers=headers("admin")).status_code == 404


@pytest.fixture
def cov_db(db, pg_test_dsn, tmp_path, monkeypatch):
    make_handbook(tmp_path)
    load_db.load(db, load_db.read_sources(HID, MODEL, tmp_path))
    user = db.execute("INSERT INTO users (email, password_hash, role) VALUES ('cov@test.com', 'x', 'learner') "
                      "ON CONFLICT (email) DO UPDATE SET role = 'learner' RETURNING id").fetchone()[0]
    db.execute("DELETE FROM figure_flags")
    db.commit()
    monkeypatch.setattr(coverage, "DSN", pg_test_dsn)
    monkeypatch.setattr(flags, "DSN", pg_test_dsn)
    monkeypatch.setattr(coverage, "REPORT_ROOT", tmp_path)
    figures = dict(db.execute("SELECT figure_number, id FROM figures").fetchall())
    return db, figures, user


def test_pages_figures_bound_review_and_reports_per_chapter(cov_db):
    db, figures, user = cov_db
    flags.save_flag(figures["2-1"], user, "charts")
    [book] = coverage.summary()["handbooks"]
    assert book["id"] == HID and book["searchable"] is True
    assert [(c["chapter"], c["pages"], c["figures"], c["bound"], c["needs_review"], c["reported"])
            for c in book["chapters"]] == [("", 2, 0, 0, 0, 0), ("1", 2, 2, 2, 1, 0), ("2", 1, 1, 1, 0, 1)]
    assert (book["pages"], book["figures"], book["bound"], book["needs_review"], book["reported"]) == (5, 3, 3, 1, 1)
    assert book["chapters"][1]["label"] == "Chapter 1"


def test_a_dismissed_report_no_longer_counts(cov_db):
    db, figures, user = cov_db
    flags.save_flag(figures["2-1"], user, "charts")
    [report] = flags.open_flags()
    flags.dismiss_flag(report["id"], user)
    [book] = coverage.summary()["handbooks"]
    assert book["reported"] == 0


def test_extraction_report_is_read_when_on_disk(cov_db):
    [book] = coverage.summary()["handbooks"]
    # make_handbook's report.json has only pdf_pages: the other numbers are unknown, not 0
    assert book["captions_found"] is None and book["unbound_regions"] is None


def test_chapter_figures_problem_figures_first(cov_db):
    db, figures, user = cov_db
    found = coverage.chapter_figures(HID, "1")
    assert found["label"] == "Chapter 1"
    assert [f["figure_number"] for f in found["figures"]] == ["1-2", "1-1"]   # 1-2 needs review
    first = found["figures"][0]
    assert first["needs_review"] is True and first["open_reports"] == 0
    assert first["image_url"] == f"/figures/{figures['1-2']}/image"


def test_unknown_handbook_or_chapter_is_none(cov_db):
    assert coverage.chapter_figures("NOPE", "1") is None
    assert coverage.chapter_figures(HID, "9") is None


def test_no_handbook(db, pg_test_dsn, monkeypatch):
    db.execute("TRUNCATE documents CASCADE")
    db.commit()
    monkeypatch.setattr(coverage, "DSN", pg_test_dsn)
    assert coverage.summary() == {"handbooks": []}
