"""Whole sentences and paragraphs for the answer model (FR-009, BR-002, BR-004).

The passage stored for a figure is one block of the PDF page, cut at 600 characters by the extractor:
it can stop in the middle of a sentence, or start in the middle of one and so lose its condition
("... already in the system vents through the drain hole"). The handbook chunks hold the same text in
whole paragraphs, so the model is given those paragraphs instead. Retrieval, ranking, thresholds, the
stored data and what the page shows are not changed.

complete_results(results)          the same results, "passage" replaced by whole text (for the model only)
whole_passage(passage, chunks)     the paragraphs of the chunks that contain the passage
trim_to_sentences(passage)         when the chunks do not contain it: drop the cut pieces
"""
import logging
import re

from backend import retrieval

MAX_CHARS = 1500           # per passage; only whole paragraphs are left out (our choice, token budget)
EXTRACT_LIMIT = 590        # extract_figures.py keeps 600 characters: this long means "probably cut"
KEY_CHARS = 60             # the end of a sentence: a heading can be glued in front of its start
SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9"\'(\[•])')
ENDS = (".", "!", "?", "]", ")", '"', "”")

# The chunks on the page of the figure's first citing paragraph and the pages around it (a paragraph
# can continue over a page). Views only, so an unknown licence or a removed figure is never read.
CHUNKS_SQL = """
    SELECT r.figure_id, c.text FROM searchable_figure_refs r
    JOIN searchable_chunks c ON c.document_id = r.document_id
         AND c.pdf_pages && ARRAY[r.pdf_page - 1, r.pdf_page, r.pdf_page + 1]
    WHERE r.position = 0 AND r.figure_id = ANY(%(ids)s::bigint[])
    ORDER BY r.figure_id, c.id"""


def squash(text):
    return " ".join(text.split())


def trim_to_sentences(passage):
    """Drop a first piece that starts in the middle of a sentence and a cut last piece. A short text
    without punctuation (a heading, a label) is left as it is."""
    text = squash(passage or "")
    if text[:1].islower():
        parts = SENTENCE_END.split(text, maxsplit=1)
        text = parts[1] if len(parts) > 1 else ""
    if len(passage or "") >= EXTRACT_LIMIT and not text.endswith(ENDS):
        parts = SENTENCE_END.split(text)
        text = " ".join(parts[:-1])
    return text


def whole_passage(passage, chunks):
    """The whole paragraphs that hold every sentence of the passage, or None when the chunks do not
    hold all of them (then the stored text may have been corrected by an admin: it must be kept)."""
    paragraphs = [squash(p) for chunk in chunks for p in chunk.split("\n\n") if p.strip()]
    keys = [s[-min(KEY_CHARS, 2 * len(s) // 3):] for s in SENTENCE_END.split(squash(passage or "")) if len(s) >= 25]
    found = []
    for key in keys:
        where = next((i for i, p in enumerate(paragraphs) if key in p), None)
        if where is None:
            return None
        found.append(where)
    if not found:
        return None
    kept, size = [], 0
    for i in range(min(found), max(found) + 1):
        if kept and size + len(paragraphs[i]) > MAX_CHARS:
            break
        kept.append(paragraphs[i])
        size += len(paragraphs[i])
    return " ".join(kept)


def chunks_of(figure_ids):
    """{figure id: [chunk text]} from the database."""
    out = {}
    with retrieval.connect(retrieval.load_index().dsn, autocommit=True) as conn:
        for figure_id, text in conn.execute(CHUNKS_SQL, {"ids": list(figure_ids)}).fetchall():
            out.setdefault(figure_id, []).append(text)
    return out


def complete_results(results, chunks_of=chunks_of):
    """Copies of the results for the answer model. If the chunks cannot be read, sentences are only
    trimmed: the answer still works."""
    ids = [r["id"] for r in results if r.get("passage") and r.get("handbook_id")]
    try:
        chunks = chunks_of(ids) if ids else {}
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("whole passages not available (%s)", type(exc).__name__)
        chunks = {}
    return [dict(r, passage=whole_passage(r.get("passage"), chunks.get(r["id"], [])) or trim_to_sentences(r.get("passage")))
            for r in results]
