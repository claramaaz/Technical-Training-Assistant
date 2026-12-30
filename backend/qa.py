"""QA queue: review and correct figures (UC-04; FR-003, BR-003). Migration 014.

queue(status, reason, handbook) -> {"items", "counts", "handbooks"}
    One item per FIGURE (several learner reports of the same figure are one item).
    status  "open"      not removed, and reported by a learner (open report), or marked for a human
                        check by the extractor (needs_review), or without a bound caption, or returned
                        with low search confidence since the last admin action on it
            "resolved"  not removed, nothing open any more, and an admin acted on it
            "removed"   removed by an admin (hidden): excluded from every search, can be restored
            "descriptions"  its description by an image model waits for a check (017)
    reason  "all" | "reported" (has learner reports) | "extraction" (needs_review or no caption)
            | "low_confidence" (was the first figure of a low-confidence result, migration 015)
    handbook  a handbook id, or None for all

figure_detail(figure_id) -> the figure, its referencing paragraphs, its open reports with the
    question that triggered them, the low-confidence questions, and its history (who did what and when).
None if unknown.

review(figure_id, admin_id, action, fields=None, note=None) -> figure_detail after the change
    "confirm"  the figure is right: open reports closed (dismissed), needs_review cleared
    "correct"  new caption, figure number (the tag; the chapter follows it), printed page, PDF page
               and/or first referencing paragraph; open reports closed (corrected); the searchable
               text is updated and the figure re-embedded, so later searches use the correction
               (UC-04 step 6). If the embedding fails, NOTHING is saved (one transaction).
    "remove"   hidden, never deleted (UC-04 A2); open reports closed (removed)
    "restore"  a removed figure comes back
    "note"     the admin cannot decide yet (A1): a note, the item stays open
    "approve_description"  the text saying what the drawing shows (017) is right, or right after the
               correction in fields["description"]: from now on the chat can use it as a source
    "reject_description"   it is not used
    Every action is recorded in figure_reviews with the admin and the time (UC-04 step 5).
    Raises QAError(message, http_status).
"""
import re
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
from migrate import connection_string  # noqa: E402

DSN = None          # None = the configured database; tests set their own
IMAGE_ROOT = None   # None = data/extracted; tests set their own
MAX_LISTED = 200
STATUSES = ("open", "resolved", "removed", "descriptions")
REASONS = ("all", "reported", "extraction", "low_confidence")
ACTIONS = ("confirm", "correct", "remove", "restore", "note", "approve_description", "reject_description")
FIGURE_NUMBER = re.compile(r"^[A-Za-z0-9]{1,4}-[A-Za-z0-9]{1,5}$")
MAX_CAPTION, MAX_PASSAGE, MAX_PAGE, MAX_NOTE = 1000, 5000, 20, 1000
MAX_DESCRIPTION = 6000


class QAError(Exception):
    """args[0]: message for the admin; args[1]: HTTP status."""


def _connect():
    from backend import retrieval
    return retrieval.connect(DSN or connection_string())   # with pgvector registered (re-embedding)


def reembed(conn, figure_id):
    """New vectors from the figure's current search_text, in the caller's transaction (ingestion/reindex.py).
    Raises if the embedding fails; the caller's transaction is then rolled back. Tests replace it."""
    import reindex
    return reindex.reembed_figure(conn, figure_id)


def _refresh_search():
    """The search keeps its list of figures in memory: reload it so a correction or a removal is used
    by the next question without restarting the server."""
    from backend import retrieval
    retrieval.load_index.cache_clear()


OPEN_REPORTS = "EXISTS (SELECT 1 FROM figure_flags fl WHERE fl.figure_id = f.id AND fl.status = 'open')"
ANY_REPORT = "EXISTS (SELECT 1 FROM figure_flags fl WHERE fl.figure_id = f.id)"
EXTRACTION = "(f.needs_review OR f.status <> 'bound')"
# A decision on the figure itself (a note or a decision on its description is not one).
DECIDED = "r.action IN ('confirmed', 'corrected', 'removed', 'restored')"
# Low confidence has no row to close: a question is open while it is newer than the last decision.
ANY_LOW = "EXISTS (SELECT 1 FROM query_log q WHERE q.low_confidence_figure_id = f.id)"
OPEN_LOW_ROWS = f"""FROM query_log q WHERE q.low_confidence_figure_id = f.id AND q.asked_at > coalesce(
    (SELECT max(r.created_at) FROM figure_reviews r WHERE r.figure_id = f.id AND {DECIDED}), '-infinity')"""
OPEN_LOW = f"EXISTS (SELECT 1 {OPEN_LOW_ROWS})"
REVIEWED = f"EXISTS (SELECT 1 FROM figure_reviews r WHERE r.figure_id = f.id AND {DECIDED})"
STATUS_SQL = {
    "open": f"NOT f.hidden AND ({OPEN_REPORTS} OR {EXTRACTION} OR {OPEN_LOW})",
    "resolved": f"NOT f.hidden AND NOT {OPEN_REPORTS} AND NOT {EXTRACTION} AND NOT {OPEN_LOW} AND {REVIEWED}",
    "removed": "f.hidden",
    "descriptions": ("NOT f.hidden AND EXISTS (SELECT 1 FROM figure_descriptions s "
                     "WHERE s.figure_id = f.id AND s.status = 'pending')"),
}


def _reason_sql(status, reason):
    if reason == "reported":
        return OPEN_REPORTS if status == "open" else ANY_REPORT
    if reason == "extraction":
        return EXTRACTION if status == "open" else f"NOT {ANY_REPORT}"
    if reason == "low_confidence":
        return OPEN_LOW if status == "open" else ANY_LOW
    return "true"


ITEM_SQL = f"""
    SELECT f.id, f.document_id, d.title, f.figure_number, f.caption, f.printed_page, f.pdf_page, f.status,
           f.needs_review, f.hidden, f.thumbnail_path IS NOT NULL, d.source_url,
           (SELECT count(*) FROM figure_flags fl WHERE fl.figure_id = f.id AND fl.status = 'open'),
           (SELECT max(fl.flagged_at) FROM figure_flags fl WHERE fl.figure_id = f.id AND fl.status = 'open'),
           lr.action, lr.created_at, u.email,
           (SELECT count(*) {OPEN_LOW_ROWS})
    FROM figures f
    JOIN documents d ON d.id = f.document_id
    LEFT JOIN LATERAL (SELECT r.action, r.created_at, r.admin_id FROM figure_reviews r
                       WHERE r.figure_id = f.id ORDER BY r.created_at DESC, r.id DESC LIMIT 1) lr ON true
    LEFT JOIN users u ON u.id = lr.admin_id"""


def _item(row):
    (fid, hid, title, number, caption, printed, pdf_page, status, review, hidden, has_thumb, source_url,
     reports, last_report, last_action, last_at, last_by, low) = row
    reasons = ((["reported"] if reports else []) + (["extraction"] if review or status != "bound" else [])
               + (["low_confidence"] if low and not hidden else []))
    return {
        "id": fid, "handbook_id": hid, "handbook": title, "figure_number": number, "caption": caption,
        "printed_page": printed, "pdf_page": pdf_page, "status": status, "needs_review": review,
        "hidden": hidden, "open_reports": reports, "reasons": reasons, "low_confidence_count": low,
        "last_report_at": last_report.isoformat() if last_report else None,
        "last_action": ({"action": last_action, "at": last_at.isoformat(), "by": last_by} if last_action else None),
        "image_url": f"/admin/figures/{fid}/image",
        "thumbnail_url": f"/admin/figures/{fid}/thumbnail" if has_thumb else None,
        "page_image_url": f"/admin/figures/{fid}/page-image",
        "source_pdf_url": f"{source_url}#page={pdf_page}" if source_url else None,
    }


def queue(status="open", reason="all", handbook=None, limit=MAX_LISTED):
    if status not in STATUSES or reason not in REASONS:
        raise QAError("unknown status or reason", 422)
    where = f"{STATUS_SQL[status]} AND {_reason_sql(status, reason)} AND (%(h)s::text IS NULL OR f.document_id = %(h)s)"
    order = ("ORDER BY 14 DESC NULLS LAST, f.document_id, f.id" if status == "open"
             else "ORDER BY f.document_id, f.pdf_page, f.id" if status == "descriptions"
             else "ORDER BY lr.created_at DESC NULLS LAST, f.id")
    with _connect() as conn:
        rows = conn.execute(f"{ITEM_SQL} WHERE {where} {order} LIMIT %(n)s", {"h": handbook, "n": limit}).fetchall()
        counts = {s: conn.execute(f"SELECT count(*) FROM figures f WHERE {STATUS_SQL[s]} "
                                  "AND (%(h)s::text IS NULL OR f.document_id = %(h)s)", {"h": handbook}).fetchone()[0]
                  for s in STATUSES}
        handbooks = [{"id": i, "title": t} for i, t in conn.execute("SELECT id, title FROM documents ORDER BY id")]
    return {"items": [_item(r) for r in rows], "counts": counts, "handbooks": handbooks}


def figure_detail(figure_id, conn=None):
    if conn is None:
        with _connect() as conn:
            return figure_detail(figure_id, conn)
    row = conn.execute(f"{ITEM_SQL} WHERE f.id = %s", (figure_id,)).fetchone()
    if row is None:
        return None
    item = _item(row)
    item["paragraphs"] = [{"position": p, "printed_page": pp, "text": t} for p, pp, t in conn.execute(
        "SELECT position, printed_page, text FROM figure_refs WHERE figure_id = %s ORDER BY position", (figure_id,))]
    described = conn.execute("SELECT description, status, model FROM figure_descriptions WHERE figure_id = %s",
                             (figure_id,)).fetchone()
    item["description"] = dict(zip(("text", "status", "model"), described)) if described else None
    item["reports"] = [{"id": i, "query": q, "reason": r, "reported_by": e, "flagged_at": at.isoformat()}
                       for i, q, r, e, at in conn.execute(
        """SELECT fl.id, fl.query, fl.reason, u.email, fl.flagged_at FROM figure_flags fl
           JOIN users u ON u.id = fl.user_id WHERE fl.figure_id = %s AND fl.status = 'open'
           ORDER BY fl.flagged_at DESC, fl.id DESC""", (figure_id,))]
    item["low_confidence_queries"] = [
        {"query": q, "score": s, "asked_at": at.isoformat()} for q, s, at in conn.execute(
            """SELECT coalesce(q.rewritten_query, q.query), q.top_score, q.asked_at FROM query_log q
               WHERE q.low_confidence_figure_id = %s ORDER BY q.asked_at DESC, q.id DESC LIMIT 10""", (figure_id,))]
    item["history"] = [{"action": a, "by": e, "at": at.isoformat(), "changes": c, "note": n}
                       for a, e, at, c, n in conn.execute(
        """SELECT r.action, u.email, r.created_at, r.changes, r.note FROM figure_reviews r
           LEFT JOIN users u ON u.id = r.admin_id WHERE r.figure_id = %s
           ORDER BY r.created_at DESC, r.id DESC""", (figure_id,))]
    return item


def _clean_note(note):
    note = " ".join((note or "").split())
    if len(note) > MAX_NOTE:
        raise QAError(f"the note is longer than {MAX_NOTE} characters", 422)
    return note or None


def _close_reports(conn, figure_id, admin_id, resolution):
    conn.execute("""UPDATE figure_flags SET status = 'resolved', resolution = %s, resolved_at = now(), resolved_by = %s
                    WHERE figure_id = %s AND status = 'open'""", (resolution, admin_id, figure_id))


def _record(conn, figure_id, admin_id, action, changes=None, note=None):
    conn.execute("INSERT INTO figure_reviews (figure_id, admin_id, action, changes, note) VALUES (%s, %s, %s, %s, %s)",
                 (figure_id, admin_id, action, Jsonb(changes) if changes else None, note))


def _corrections(conn, fig, fields):
    """{field: (old, new)} of the fields that really change, checked. Raises QAError."""
    (fid, hid, number, caption, printed, pdf_page, passage) = fig
    new, changes = {}, {}
    if "caption" in fields:
        new["caption"] = " ".join(str(fields["caption"] or "").split())
        if not new["caption"] or len(new["caption"]) > MAX_CAPTION:
            raise QAError(f"the caption is required (at most {MAX_CAPTION} characters)", 422)
    if "figure_number" in fields:
        new["figure_number"] = str(fields["figure_number"] or "").strip()
        if not FIGURE_NUMBER.match(new["figure_number"]):
            raise QAError("the figure number must look like 4-12 or A-3", 422)
    if "printed_page" in fields:
        new["printed_page"] = str(fields["printed_page"] or "").strip()
        if not new["printed_page"] or len(new["printed_page"]) > MAX_PAGE:
            raise QAError("the printed page is required, for example 4-12", 422)
    if "pdf_page" in fields:
        try:
            new["pdf_page"] = int(fields["pdf_page"])
        except (TypeError, ValueError):
            raise QAError("the PDF page must be a whole number", 422) from None
    if "passage" in fields:
        new["passage"] = " ".join(str(fields["passage"] or "").split())
        if len(new["passage"]) > MAX_PASSAGE:
            raise QAError(f"the paragraph is longer than {MAX_PASSAGE} characters", 422)
    old = {"caption": caption, "figure_number": number, "printed_page": printed, "pdf_page": pdf_page,
           "passage": passage or ""}
    for key, value in new.items():
        if value != old[key]:
            changes[key] = [old[key], value]
    if not changes:
        raise QAError("nothing was changed", 422)
    if "pdf_page" in changes and not conn.execute(
            "SELECT 1 FROM pages WHERE document_id = %s AND pdf_index = %s", (hid, changes["pdf_page"][1])).fetchone():
        raise QAError("this PDF page does not exist in the handbook", 422)
    if "figure_number" in changes and conn.execute(
            "SELECT 1 FROM figures WHERE document_id = %s AND figure_number = %s AND id <> %s",
            (hid, changes["figure_number"][1], fid)).fetchone():
        raise QAError(f"figure {changes['figure_number'][1]} already exists in this handbook", 409)
    return changes


def _new_search_text(text, changes):
    """The stored figure document with the corrected caption / paragraph (SPEC 5.1: heading, caption,
    paragraphs, one per line). A part not found in the text is added, so it is searched anyway."""
    for key in ("caption", "passage"):
        if key not in changes:
            continue
        old, new = changes[key]
        if old and old in text:
            text = text.replace(old, new, 1)
        elif new:
            text = f"{text}\n{new}" if text else new
    return text


def _review_description(conn, figure_id, admin_id, action, fields, note):
    row = conn.execute("SELECT description FROM figure_descriptions WHERE figure_id = %s FOR UPDATE",
                       (figure_id,)).fetchone()
    if row is None:
        raise QAError("this figure has no description", 409)
    text, changes = row[0], None
    if action == "approve_description" and "description" in fields:
        new = " ".join(str(fields["description"] or "").split())
        if not new or len(new) > MAX_DESCRIPTION:
            raise QAError(f"the description is required (at most {MAX_DESCRIPTION} characters)", 422)
        if new != text:
            changes, text = {"description": [text, new]}, new
    status = "approved" if action == "approve_description" else "rejected"
    conn.execute("""UPDATE figure_descriptions SET description = %s, status = %s, reviewed_by = %s, reviewed_at = now()
                    WHERE figure_id = %s""", (text, status, admin_id, figure_id))
    _record(conn, figure_id, admin_id, f"description_{status}", changes=changes, note=note)


def review(figure_id, admin_id, action, fields=None, note=None):
    if action not in ACTIONS:
        raise QAError("unknown action", 422)
    note = _clean_note(note)
    with _connect() as conn:
        fig = conn.execute(
            """SELECT f.id, f.document_id, f.figure_number, f.caption, f.printed_page, f.pdf_page,
                      (SELECT r.text FROM figure_refs r WHERE r.figure_id = f.id AND r.position = 0),
                      f.hidden, f.search_text
               FROM figures f WHERE f.id = %s FOR UPDATE""", (figure_id,)).fetchone()
        if fig is None:
            raise QAError("figure not found", 404)
        hidden, search_text = fig[7], fig[8]
        if action == "restore" and not hidden:
            raise QAError("this figure is not removed", 409)
        if action in ("confirm", "correct", "remove", "approve_description", "reject_description") and hidden:
            raise QAError("this figure is removed: restore it first", 409)
        try:
            if action == "note":
                if not note:
                    raise QAError("write the note", 422)
                _record(conn, figure_id, admin_id, "note", note=note)
            elif action in ("approve_description", "reject_description"):
                _review_description(conn, figure_id, admin_id, action, fields or {}, note)
            elif action == "confirm":
                conn.execute("UPDATE figures SET needs_review = false WHERE id = %s", (figure_id,))
                _close_reports(conn, figure_id, admin_id, "dismissed")
                _record(conn, figure_id, admin_id, "confirmed", note=note)
            elif action == "remove":
                conn.execute("UPDATE figures SET hidden = true WHERE id = %s", (figure_id,))
                _close_reports(conn, figure_id, admin_id, "removed")
                _record(conn, figure_id, admin_id, "removed", note=note)
            elif action == "restore":
                conn.execute("UPDATE figures SET hidden = false WHERE id = %s", (figure_id,))
                _record(conn, figure_id, admin_id, "restored", note=note)
            else:
                changes = _corrections(conn, fig[:7], fields or {})
                values = {k: v[1] for k, v in changes.items() if k != "passage"}
                values["search_text"] = _new_search_text(search_text, changes)
                sets = ", ".join(f"{k} = %({k})s" for k in values)
                conn.execute(f"UPDATE figures SET {sets}, needs_review = false WHERE id = %(id)s",
                             dict(values, id=figure_id))
                if "passage" in changes:
                    updated = conn.execute("UPDATE figure_refs SET text = %s WHERE figure_id = %s AND position = 0",
                                           (changes["passage"][1], figure_id)).rowcount
                    if not updated and changes["passage"][1]:
                        page = conn.execute("SELECT pdf_page, printed_page FROM figures WHERE id = %s",
                                            (figure_id,)).fetchone()
                        conn.execute("""INSERT INTO figure_refs (figure_id, position, pdf_page, printed_page, text)
                                        VALUES (%s, 0, %s, %s, %s)""", (figure_id, *page, changes["passage"][1]))
                _close_reports(conn, figure_id, admin_id, "corrected")
                _record(conn, figure_id, admin_id, "corrected", changes=changes, note=note)
                if values["search_text"] != search_text:
                    reembed(conn, figure_id)   # raises -> the whole correction is rolled back
        except psycopg.errors.UniqueViolation:
            raise QAError("another figure of this handbook already has this number", 409) from None
        detail = figure_detail(figure_id, conn)
    _refresh_search()
    return detail


def file_for(figure_id, kind):
    """The image file of any figure, removed ones included (the admin must see what he restores).
    kind: image | thumbnail | page-image. The path comes from the database, never from the URL, and
    must stay inside the image folder."""
    column = {"image": "f.image_path", "thumbnail": "f.thumbnail_path", "page-image": "p.image_path"}[kind]
    with _connect() as conn:
        row = conn.execute(f"""SELECT {column} FROM figures f
                               LEFT JOIN pages p ON p.document_id = f.document_id AND p.pdf_index = f.pdf_page
                               WHERE f.id = %s""", (figure_id,)).fetchone()
    if not row or not row[0]:
        return None
    root = Path(IMAGE_ROOT or ROOT / "data" / "extracted").resolve()
    path = (root / row[0]).resolve()
    return path if path.is_relative_to(root) and path.is_file() else None
