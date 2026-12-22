"""Coverage map for the admin (FR-006, UC-08; brief section 6).

summary() -> {"handbooks": [...]}, one entry per handbook in the database (searchable or not, so the
    admin also sees a handbook that is still loading or failed), each with its chapters:
        pages        pages processed (pages table; a chapter is the part before "-" of the printed
                     page number, "4-12" -> "4"; pages without a printed number are "front matter")
        figures      figures extracted
        bound        figures with a bound caption (status "bound")
        needs_review figures the extractor marked for a human check (needs_review)
        reported     figures with at least one open "Wrong figure" report (QA queue, UC-03)
    plus, per handbook, the extraction report (data/extracted/<id>/report.json) when it is on disk:
    captions found and regions without a caption. Regions without a caption are not loaded into the
    database, so they are known per handbook only, not per chapter.

chapter_figures(handbook_id, chapter) -> the figures of one chapter (UC-08 step 4), problem figures
    first, with what is needed to send them to the QA queue (UC-04). None if there is no such chapter.
"""
import sys
from pathlib import Path

import psycopg

from backend import ingest_jobs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
from migrate import connection_string  # noqa: E402

DSN = None          # None = the configured database; tests set their own
REPORT_ROOT = None  # None = the repository (data/extracted/<id>/report.json); tests set their own
FRONT = ""          # the chapter of pages without a printed number

DOCUMENTS_SQL = """
    SELECT id, title, status, searchable, pdf_pages, licence IS NOT NULL
    FROM documents ORDER BY id"""

# One row per (handbook, chapter) that has pages or figures.
CHAPTERS_SQL = """
    WITH p AS (
        SELECT document_id, coalesce(split_part(printed_number, '-', 1), '') AS chapter, count(*) AS pages
        FROM pages GROUP BY 1, 2
    ), f AS (
        SELECT f.document_id, f.chapter,
               count(*) AS figures,
               count(*) FILTER (WHERE f.status = 'bound') AS bound,
               count(*) FILTER (WHERE f.needs_review) AS needs_review,
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM figure_flags fl
                                              WHERE fl.figure_id = f.id AND fl.status = 'open')) AS reported
        FROM figures f GROUP BY 1, 2
    )
    SELECT coalesce(p.document_id, f.document_id), coalesce(p.chapter, f.chapter),
           coalesce(p.pages, 0), coalesce(f.figures, 0), coalesce(f.bound, 0),
           coalesce(f.needs_review, 0), coalesce(f.reported, 0)
    FROM p FULL JOIN f ON f.document_id = p.document_id AND f.chapter = p.chapter"""

FIGURES_SQL = """
    SELECT f.id, f.figure_number, f.caption, f.printed_page, f.status, f.needs_review,
           f.thumbnail_path IS NOT NULL,
           (SELECT count(*) FROM figure_flags fl WHERE fl.figure_id = f.id AND fl.status = 'open')
    FROM figures f
    WHERE f.document_id = %s AND f.chapter = %s"""


def _connect():
    return psycopg.connect(DSN or connection_string())


def chapter_label(chapter):
    """How a chapter is named on the page: "4" -> "Chapter 4", "A" -> "Appendix A", "G" -> "Glossary"."""
    if chapter == FRONT:
        return "Front matter"
    if chapter.isdigit():
        return f"Chapter {chapter}"
    if chapter == "G":
        return "Glossary"
    if chapter == "I":
        return "Index"
    if len(chapter) == 1 and chapter.isalpha():
        return f"Appendix {chapter}"
    return f"Section {chapter}"


def _chapter_order(chapter):
    """Front matter first, then chapters in number order, then appendices, glossary, index."""
    if chapter == FRONT:
        return (0, 0, "")
    if chapter.isdigit():
        return (1, int(chapter), "")
    return (2, {"G": 1, "I": 2}.get(chapter, 0), chapter)


def _figure_order(number):
    head, _, tail = number.partition("-")
    return (_chapter_order(head), int(tail) if tail.isdigit() else 0, number)


def summary():
    with _connect() as conn:
        documents = conn.execute(DOCUMENTS_SQL).fetchall()
        rows = conn.execute(CHAPTERS_SQL).fetchall()
    chapters = {}
    for doc_id, chapter, pages, figures, bound, review, reported in rows:
        chapters.setdefault(doc_id, []).append({
            "chapter": chapter, "label": chapter_label(chapter), "pages": pages, "figures": figures,
            "bound": bound, "needs_review": review, "reported": reported})
    out = []
    for doc_id, title, status, searchable, pdf_pages, has_licence in documents:
        mine = sorted(chapters.get(doc_id, []), key=lambda c: _chapter_order(c["chapter"]))
        report = ingest_jobs.read_report(doc_id, root=REPORT_ROOT) or {}
        out.append({
            "id": doc_id, "title": title, "status": status, "searchable": searchable,
            "licence_known": has_licence, "pdf_pages": pdf_pages,
            "pages": sum(c["pages"] for c in mine),
            "figures": sum(c["figures"] for c in mine),
            "bound": sum(c["bound"] for c in mine),
            "needs_review": sum(c["needs_review"] for c in mine),
            "reported": sum(c["reported"] for c in mine),
            "captions_found": report.get("captions_found"),
            "unbound_regions": report.get("unbound_regions"),
            "chapters": mine,
        })
    return {"handbooks": out}


def chapter_figures(handbook_id, chapter):
    with _connect() as conn:
        if conn.execute("SELECT 1 FROM documents WHERE id = %s", (handbook_id,)).fetchone() is None:
            return None
        rows = conn.execute(FIGURES_SQL, (handbook_id, chapter)).fetchall()
    if not rows:
        return None
    figures = [{
        "id": fid, "figure_number": number, "caption": caption, "printed_page": page, "status": status,
        "needs_review": review, "open_reports": reports,
        "image_url": f"/figures/{fid}/image",
        "thumbnail_url": f"/figures/{fid}/thumbnail" if has_thumb else None,
    } for fid, number, caption, page, status, review, has_thumb, reports in rows]
    figures.sort(key=lambda f: (not (f["needs_review"] or f["open_reports"] or f["status"] != "bound"),
                                _figure_order(f["figure_number"])))
    return {"handbook_id": handbook_id, "chapter": chapter, "label": chapter_label(chapter), "figures": figures}
