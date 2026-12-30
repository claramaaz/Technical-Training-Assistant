"""Complete passages for the figures: whole paragraphs instead of text cut at 600 characters.

Usage (from the repository root, after extract_figures.py; chunk_text.py need not run before):
    python ingestion/passages.py FAA-H-8083-15B              # figures.jsonl (then embed and load)
    python ingestion/passages.py FAA-H-8083-15B --database   # also the rows already loaded

Why: extract_figures.py kept text[:600] of each text BLOCK that cites a figure. A block can start in the
middle of a sentence (the paragraph began in the previous column), the 600 characters can end in the
middle of one, and "proceed as follows:" was stored without its steps. In the 27 Dec test the language
models completed such sentences with invented facts ("15 degrees plus half of the ... turn rate").

What is stored instead, from the paragraphs chunk_text.py already joins over columns and pages:
  1. the whole paragraph that cites the figure;
  2. when it ends with ":" (a list or steps follow), the next paragraphs of the same section and of its
     sub-headings, each with its heading ("Class A Airspace: Generally, ...");
  3. never more than MAX_PASSAGE characters, cut only at the end of a sentence.
A citation that is not found in the body text (for example in a box) keeps its old text, cut back to its last
whole sentence. A figure corrected by an Admin (figure_reviews) is never overwritten.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
from chunk_text import build_sections, figure_areas, read_events  # noqa: E402
from extract_figures import expand_mentions  # noqa: E402

MAX_PASSAGE = 2000
OLD_LIMIT = 600            # what extract_figures.py kept
# End of a sentence: . ! ? and closing marks, then a space and something that starts a sentence.
SENTENCE_BREAK = re.compile(r'[.!?][)\]”"’]*(?:\s*\[[^\]]*\])?(?=\s+[A-Z0-9•“"(\[]|\s*$)')
ABBREVIATION = re.compile(r"(?:\b(?:e\.g|i\.e|etc|vs|approx|No|Fig|St|Mr|Dr|U\.S)|\b[A-Z])\.$")


def squash(text):
    return re.sub(r"[\s\-‐‑­]+", "", text)


def whole_sentences(text, limit=MAX_PASSAGE):
    """text cut after its last complete sentence within limit; the text itself when it is complete."""
    head = text[:limit]
    ends = [m.end() for m in SENTENCE_BREAK.finditer(head) if not ABBREVIATION.search(head[:m.start() + 1])]
    if len(text) <= limit and (not ends or text.rstrip().endswith(":") or ends[-1] == len(text.rstrip())):
        return text.strip()
    return head[:ends[-1]].strip() if ends else head.rsplit(" ", 1)[0].strip()


def paragraphs_of(doc, figures_path):
    """[(heading path, paragraph)] in reading order."""
    return [(tuple(path), p) for path, paras in build_sections(read_events(doc, figure_areas(figures_path)))
            for p in paras]


def with_continuation(paras, i, limit=MAX_PASSAGE):
    """Paragraph i, plus the list or steps after it when it announces them with ':'."""
    section, p = paras[i]
    last = section
    text = p["text"]
    if text.rstrip().rstrip("]").endswith(":") or re.search(r":\s*\[[^\]]*\]\s*$", text):
        for path, q in paras[i + 1:]:
            piece = q["text"] if path == last or not path else f"{path[-1]}: {q['text']}"
            if path[:len(section)] != section or len(text) + 1 + len(piece) > limit:
                break
            text += " " + piece
            last = path
    return whole_sentences(text, limit)


def find(ref, number, paras):
    """Index of the paragraph this citation comes from, or None: it cites the figure on the same page
    and shares the most text with the stored piece."""
    old = squash(ref["text"])
    probes = [old[k:k + 40] for k in range(0, max(len(old) - 39, 1), 40)]
    best = None
    for i, (_s, p) in enumerate(paras):
        if not any(pg == ref["pdf_page"] for pg, _label in p["pages"]) or number not in expand_mentions(p["text"]):
            continue
        text = squash(p["text"])
        share = sum(probe in text for probe in probes) / len(probes)
        if share > 0 and (best is None or share > best[0]):
            best = (share, i)
    return best[1] if best else None


def improve(figures, paras):
    """Replace the text of every citation in place. Returns the counts."""
    counts = {"citations": 0, "whole_paragraph": 0, "kept_old_text": 0}
    for f in figures:
        for ref in f["referencing_paragraphs"]:
            counts["citations"] += 1
            i = find(ref, f["figure_number"], paras)
            if i is None:
                counts["kept_old_text"] += 1
                if len(ref["text"]) >= OLD_LIMIT:
                    ref["text"] = whole_sentences(ref["text"], OLD_LIMIT)
            else:
                counts["whole_paragraph"] += 1
                ref["text"] = with_continuation(paras, i)
    return counts


def update_database(conn, handbook_id, figures, chunks):
    """Write the new passages and search texts of a loaded handbook, in one transaction. Returns
    (figure ids whose search text changed, figures left alone because an Admin corrected them)."""
    from load_db import build_documents
    reviewed = {n for (n,) in conn.execute(
        """SELECT DISTINCT f.figure_number FROM figures f JOIN figure_reviews r ON r.figure_id = f.id
           WHERE f.document_id = %s AND r.action = 'corrected'""", (handbook_id,))}
    ids = dict(conn.execute("SELECT figure_number, id FROM figures WHERE document_id = %s", (handbook_id,)).fetchall())
    changed = []
    with conn.transaction():
        for f, d in zip(figures, build_documents(figures, chunks)):
            fid = ids.get(f["figure_number"])
            if fid is None or f["figure_number"] in reviewed:
                continue
            for position, ref in enumerate(f["referencing_paragraphs"]):
                conn.execute("UPDATE figure_refs SET text = %s WHERE figure_id = %s AND position = %s",
                             (ref["text"], fid, position))
            if conn.execute("UPDATE figures SET search_text = %s WHERE id = %s AND search_text <> %s",
                            (d["embed_text"], fid, d["embed_text"])).rowcount:
                changed.append(fid)
    return changed, sorted(reviewed)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("handbook_id")
    parser.add_argument("--database", action="store_true", help="also update the loaded rows and their vectors")
    args = parser.parse_args()
    import pymupdf
    folder = ROOT / "data" / "extracted" / args.handbook_id
    path = folder / "figures.jsonl"
    if not path.exists():
        sys.exit(f"{path} not found: run ingestion/extract_figures.py first")
    figures = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    with pymupdf.open(ROOT / "data" / "raw" / f"{args.handbook_id}.pdf") as doc:
        counts = improve(figures, paragraphs_of(doc, path))
    path.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in figures), encoding="utf-8")
    print(f"{args.handbook_id}: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    if args.database:
        import psycopg
        from pgvector.psycopg import register_vector
        from migrate import connection_string
        import reindex
        chunks = [json.loads(x) for x in (folder / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        with psycopg.connect(connection_string()) as conn:
            register_vector(conn)
            changed, reviewed = update_database(conn, args.handbook_id, figures, chunks)
            rows = conn.execute("SELECT id, search_text FROM figures WHERE id = ANY(%s) ORDER BY id", (changed,)).fetchall()
            print(f"  database: {reindex.rebuild(conn, rows)} figures updated and embedded again; "
                  f"corrected by an Admin and left alone: {reviewed or 'none'}")


if __name__ == "__main__":
    main()
