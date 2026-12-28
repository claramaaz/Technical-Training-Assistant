"""Replace an already loaded handbook by a new upload of its PDF (UC-01 A5; FR-001, BR-003).

Usage (from the repository root; run by the upload job after the extraction steps):
    python ingestion/reingest.py FAA-H-8083-15B

A failed re-ingest keeps the old data:
  - the new PDF is processed under the staging id "<id>.reingest", so the extraction steps never
    touch the files or the rows of the handbook in use;
  - everything slow (page images, thumbnails, API embeddings) is done first, with no database change;
  - then the staging files take the place of the old ones, and the rows are replaced in ONE
    transaction. If it fails, it is rolled back and the old files are put back.
Old files are never deleted: they are renamed "<name>.old-<date>".

Admin work is kept (UC-04, BR-003). Figures are updated in place, matched by figure number, so
their reports and history stay. A corrected figure keeps its corrected fields; a removed figure
stays removed; a figure the new PDF no longer has is hidden (not deleted) and can be restored.
"""
import shutil
import sys
from datetime import datetime
from pathlib import Path

import fitz  # PyMuPDF
import psycopg
from pgvector.psycopg import register_vector
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ingestion"))
from backend import embedding  # noqa: E402
import load_db  # noqa: E402
from make_thumbnails import MAX_SIDE, QUALITY as THUMB_QUALITY, thumbnail_key  # noqa: E402
from migrate import connection_string  # noqa: E402
from render_pages import DPI, QUALITY as PAGE_QUALITY, page_key  # noqa: E402

SUFFIX = ".reingest"
GONE_NOTE = "not found in the re-ingested PDF"


def staging_id(handbook_id):
    return handbook_id + SUFFIX


def read_staged(handbook_id, root=ROOT):
    """The extracted files of the staging id, renamed to the real handbook id."""
    staged = staging_id(handbook_id)
    src = load_db.read_sources(staged, root=root)
    src["document"]["id"] = handbook_id
    src["image_keys"] = [key.replace(staged, handbook_id, 1) for key in src["image_keys"]]
    for chunk in src["chunks"]:
        chunk["chunk_id"] = chunk["chunk_id"].replace(staged, handbook_id, 1)
    return src


def render_staged(handbook_id, src, root=ROOT):
    """Page images (UC-07) and thumbnails (NFR-001) of the new PDF, in the staging folder."""
    extracted = Path(root) / "data" / "extracted"
    folder = extracted / staging_id(handbook_id)
    (folder / "pages").mkdir(parents=True, exist_ok=True)
    (folder / "thumbnails").mkdir(parents=True, exist_ok=True)
    with fitz.open(Path(root) / "data" / "raw" / f"{staging_id(handbook_id)}.pdf") as pdf:
        for pdf_index, _printed in src["pages"]:
            name = Path(page_key(handbook_id, pdf_index)).name
            pdf[pdf_index - 1].get_pixmap(dpi=DPI).save(folder / "pages" / name, jpg_quality=PAGE_QUALITY)
    for key in src["image_keys"]:
        source = folder / "figures" / Path(key).name
        if source.is_file():
            with Image.open(source) as im:
                im = im.convert("RGB")
                im.thumbnail((MAX_SIDE, MAX_SIDE))
                im.save(folder / "thumbnails" / Path(thumbnail_key(handbook_id, key)).name, "WEBP",
                        quality=THUMB_QUALITY)


def keep_old_images(handbook_id, root=ROOT):
    """Copy to the staging folder the old images that have no new file, so a figure hidden because
    the new PDF lacks it can still be shown to the admin and restored."""
    extracted = Path(root) / "data" / "extracted"
    for sub in ("figures", "thumbnails"):
        for old in (extracted / handbook_id / sub).glob("*"):
            new = extracted / staging_id(handbook_id) / sub / old.name
            if not new.exists():
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, new)


def _moves(handbook_id, root, stamp):
    """[(staging path, real path, where the old one goes)] for every file of a handbook."""
    data = Path(root) / "data"
    staged, old = staging_id(handbook_id), f"{handbook_id}.old-{stamp}"
    patterns = [("extracted", "{}"), ("raw", "{}.pdf"), ("raw", "{}.meta.json"),
                ("inspect", "{}_pages.csv"), ("inspect", "{}_captions.csv")]
    return [(data / folder / name.format(staged), data / folder / name.format(handbook_id),
             data / folder / name.format(old)) for folder, name in patterns]


def swap_files(handbook_id, root=ROOT, stamp=None):
    """Put the staging files in place of the old ones. Returns undo(), which puts everything back."""
    done = []

    def undo():
        for source, target in reversed(done):
            target.rename(source)

    try:
        for staged, real, old in _moves(handbook_id, root, stamp or datetime.now().strftime("%Y%m%d-%H%M%S")):
            if not staged.exists():
                continue
            if real.exists():
                real.rename(old)
                done.append((real, old))
            staged.rename(real)
            done.append((staged, real))
    except OSError:
        undo()
        raise
    return undo


def _existing_figures(conn, handbook_id):
    """The stored figures with what an admin did on them. "original" is the number the extractor gave,
    before any correction of the number: that is what a new extraction will find again."""
    rows = conn.execute("""
        SELECT f.id, f.figure_number,
               coalesce((SELECT r.changes->'figure_number'->>0 FROM figure_reviews r
                         WHERE r.figure_id = f.id AND r.changes ? 'figure_number'
                         ORDER BY r.created_at, r.id LIMIT 1), f.figure_number),
               EXISTS (SELECT 1 FROM figure_reviews r WHERE r.figure_id = f.id AND r.action = 'corrected'),
               EXISTS (SELECT 1 FROM figure_reviews r WHERE r.figure_id = f.id AND r.action = 'confirmed'),
               f.hidden
        FROM figures f WHERE f.document_id = %s""", (handbook_id,)).fetchall()
    return [dict(zip(("id", "number", "original", "corrected", "confirmed", "hidden"), row)) for row in rows]


def match_figures(numbers, existing):
    """For each new figure number: the stored figure it replaces (dict), None for a new figure, or
    "skip" when an admin already gave this number to another figure."""
    by_original = {e["original"]: e for e in existing}
    by_number = {e["number"]: e for e in existing}
    matches = [by_original.get(n) for n in numbers]
    claimed = {m["id"] for m in matches if m}
    seen = set()
    for i, number in enumerate(numbers):
        if number in seen:
            matches[i] = "skip"
        elif matches[i] is None and number in by_number:
            row = by_number[number]
            matches[i] = "skip" if row["id"] in claimed else row
            claimed.add(row["id"])
        seen.add(number)
    return matches


def replace_rows(conn, handbook_id, src, model=None, api_vectors=None):
    """Replace the rows of one handbook in ONE transaction. conn: autocommit, pgvector registered.
    Returns how many figures were updated, added, kept as corrected and hidden."""
    counts = {"updated": 0, "added": 0, "corrected_kept": 0, "hidden": 0}
    with conn.transaction():
        conn.execute("SELECT 1 FROM documents WHERE id = %s FOR UPDATE", (handbook_id,))
        conn.execute("""UPDATE documents SET title = %(title)s, source_url = %(source_url)s, licence = %(licence)s,
                            retrieved_at = %(retrieved_at)s, sha256 = %(sha256)s, bytes = %(bytes)s,
                            pdf_pages = %(pdf_pages)s, embedding_model = %(embedding_model)s,
                            status = 'loaded', loaded_at = now()
                        WHERE id = %(id)s""", src["document"])
        conn.execute("DELETE FROM pages WHERE document_id = %s", (handbook_id,))
        for pdf_index, printed in src["pages"]:
            conn.execute("""INSERT INTO pages (document_id, pdf_index, printed_number, image_path)
                            VALUES (%s, %s, %s, %s)""",
                         (handbook_id, pdf_index, printed, page_key(handbook_id, pdf_index)))
        conn.execute("DELETE FROM chunks WHERE document_id = %s", (handbook_id,))
        for c, vector in zip(src["chunks"], src["chunk_vectors"]):
            conn.execute("""INSERT INTO chunks (document_id, chunk_id, chapter, heading_path, text, embed_text, words,
                                                pdf_pages, printed_pages, figure_mentions, embedding)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                         (handbook_id, c["chunk_id"], c["chapter"], c["heading_path"], c["text"], c["embed_text"],
                          c["words"], c["pdf_pages"], c["printed_pages"], c["figure_mentions"], vector))

        existing = _existing_figures(conn, handbook_id)
        matches = match_figures([f["figure_number"] for f in src["figures"]], existing)
        for i, (f, match) in enumerate(zip(src["figures"], matches)):
            if match == "skip":
                continue
            key = src["image_keys"][i]
            image = {"status": f["status"], "rotation": f.get("rotation", 0), "bbox": f.get("bbox"),
                     "caption_bbox": f.get("caption_bbox"), "image_path": key,
                     "thumbnail_path": thumbnail_key(handbook_id, key)}
            content = {"caption": f["caption"], "pdf_page": f["pdf_page"], "printed_page": f["printed_page"],
                       "needs_review": "needs_review" in f and not (match and match["confirmed"]),
                       "search_text": src["search_texts"][i], "embedding": src["figure_vectors"][i]}
            if match and match["corrected"]:
                values = image                      # the admin's fields and their vectors stay
                counts["corrected_kept"] += 1
            else:
                values = {**image, **content}
                counts["updated" if match else "added"] += 1
            if match:
                sets = ", ".join(f"{k} = %({k})s" for k in values)
                conn.execute(f"UPDATE figures SET {sets} WHERE id = %(id)s", {**values, "id": match["id"]})
                if match["corrected"]:
                    continue
                figure_id = match["id"]
                conn.execute("DELETE FROM figure_refs WHERE figure_id = %s", (figure_id,))
            else:
                values = {**values, "document_id": handbook_id, "figure_number": f["figure_number"]}
                figure_id = conn.execute(
                    f"INSERT INTO figures ({', '.join(values)}) VALUES ({', '.join(f'%({k})s' for k in values)}) "
                    "RETURNING id", values).fetchone()[0]
            for position, ref in enumerate(f["referencing_paragraphs"]):
                conn.execute("""INSERT INTO figure_refs (figure_id, position, pdf_page, printed_page, text)
                                VALUES (%s, %s, %s, %s, %s)""",
                             (figure_id, position, ref["pdf_page"], ref["printed_page"], ref["text"]))
            if api_vectors is not None:
                conn.execute("""INSERT INTO figure_text_embeddings (figure_id, model, embedding) VALUES (%s, %s, %s)
                                ON CONFLICT (figure_id, model) DO UPDATE
                                SET embedding = EXCLUDED.embedding, embedded_at = now()""",
                             (figure_id, model, api_vectors[i]))

        claimed = {m["id"] for m in matches if isinstance(m, dict)}
        for e in existing:
            if e["id"] not in claimed and not e["hidden"]:
                conn.execute("UPDATE figures SET hidden = true WHERE id = %s", (e["id"],))
                conn.execute("INSERT INTO figure_reviews (figure_id, action, note) VALUES (%s, 'removed', %s)",
                             (e["id"], GONE_NOTE))
                counts["hidden"] += 1
    return counts


def connect():
    conn = psycopg.connect(connection_string(), autocommit=True)
    register_vector(conn)
    return conn


def reingest(handbook_id, root=ROOT, connect=connect, model=None, api=embedding.embed_api):
    """Prepare everything, then swap the files and replace the rows. Raises and keeps the old data."""
    model = model or embedding.configured_model()
    src = read_staged(handbook_id, root)
    load_db.record_skipped(staging_id(handbook_id), src, root)   # moves with the folder at the swap
    render_staged(handbook_id, src, root)
    api_vectors = api(model, src["search_texts"], "document") if embedding.is_api_model(model) else None
    keep_old_images(handbook_id, root)
    undo = swap_files(handbook_id, root)
    try:
        # A new connection only now: Neon closes a connection left idle during a long computation.
        with connect() as conn:
            return replace_rows(conn, handbook_id, src, model, api_vectors)
    except BaseException:
        undo()
        raise


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python ingestion/reingest.py <handbook-id>")
    try:
        counts = reingest(sys.argv[1])
    except (load_db.LoadError, embedding.EmbeddingError, psycopg.Error, OSError) as exc:
        sys.exit(f"re-ingest failed, the old data is kept: {exc}")
    print(f"{sys.argv[1]} replaced: {counts}")


if __name__ == "__main__":
    main()
