"""Search over the figure documents (baseline v2, SPEC 5.1), reading from PostgreSQL.

retrieve(query, k) embeds the question with the same model and query prefix as
evaluation/figure_retrieval.py, asks the database for the k figures nearest to it and
returns them, or an empty result when the best score is too low.

All data access is in load_index() (descriptions of the figures) and rank() (the
nearest-neighbour query). They read ONLY the views searchable_figures and
searchable_figure_refs, never the tables, so a document with an unknown licence, or
one that is not fully loaded, can never be returned (BR-001). There is no file-based
fallback any more.

Connection: POSTGRES_* variables from the environment or .env, host 127.0.0.1 (the
same code as ingestion/migrate.py and the loader).

Joint text + image retrieval (P7-30, brief section 4). RETRIEVAL_MODE (environment or .env) chooses
how the figures are ranked:
    text  = the text search above (bge-small on caption + citing paragraph). Default.
    image = CLIP: the question is compared with the figure IMAGE (ingestion/embed_images.py).
    joint = both lists fused with Reciprocal Rank Fusion (fuse_rrf()).
    passages = figures found through the PASSAGES of the handbook (chunks): the question is compared
               with every chunk, and a chunk that mentions "Figure 3-3" gives its score to figure 3-3.
    hybrid   = the text list and the passages list fused with RRF (SRS UC-02 step 3: the system
               searches the stored text and figures together).
    reformulated = P7-33 experiment: the text list of the ORIGINAL question and the text list of the
               question rewritten by the LLM in handbook words (backend/reformulate.py), fused with
               RRF. If the rewrite fails, the original question alone is used (same as "text").
In every mode the "no answer" decision and the confidence use the TEXT similarity of the best text
match, the score the thresholds were set on: the image score of CLIP is on another scale.

Text embedding model (P7-57, supervisor 13 Nov 2026). EMBEDDING_MODEL (environment or .env) chooses
the model of the TEXT vectors, for the question and for the stored figures/chunks (backend/embedding.py):
bge-small (default, figures.embedding) or an API model (gemini-embedding-001, text-embedding-3-small,
stored in figure_text_embeddings / chunk_text_embeddings, migration 010). Every model has its own
thresholds (thresholds()): cosine scores are on a different scale for each model.
"""
import contextvars
import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evaluation"))
sys.path.insert(0, str(ROOT / "ingestion"))
# Reused, not copied: the query prefix is the one that was evaluated, and the
# connection settings are the ones the loader uses.
from baseline_retrieval import QUERY_PREFIX, load_model  # noqa: E402
from migrate import connection_string, read_env_file  # noqa: E402

from backend import dbpool, embedding  # noqa: E402

MODEL_NAME = "BAAI/bge-small-en-v1.5"

# P7-30. Same name as ingestion/embed_images.py: the question and the images must use one model.
IMAGE_MODEL_NAME = "clip-ViT-B-32"
MODES = ("text", "image", "joint", "passages", "hybrid", "reformulated")
DEFAULT_MODE = "text"
# Reciprocal Rank Fusion: score = sum over the lists of 1 / (RRF_K + rank). 60 is the value of the
# paper that introduced it (Cormack, Clarke and Buettcher, SIGIR 2009); not tuned on our questions.
RRF_K = 60
# How many figures each list gives to the fusion. A figure ranked 6th by text and 1st by image
# must still be able to reach the top 5, so the lists are longer than k.
CANDIDATES = 50
# How many chunks (passages) are read to build the passages list. Several chunks can cite the same
# figure, so the list of figures is shorter than this.
CHUNK_CANDIDATES = 100
# CLIP reads at most 77 tokens; a longer question would raise an error. Questions are short.
CLIP_MAX_WORDS = 50

# PROVISIONAL. Chosen by looking at the scores of the same 23 answerable questions
# and 2 no-answer questions (Q001-Q025) that it is then tested on, so it is NOT
# validated. The margin is tiny: Q017's correct top-1 scores 0.653, Q025 (no answer)
# scores 0.626. Must be re-set on a separate set with more no-answer questions.
THRESHOLD = 0.65

# PROVISIONAL, like THRESHOLD: a placeholder so the low-confidence notice can be built and tested
# (FR-002, UC-02 A3, brief section 12). Between THRESHOLD and this value the best figure is shown
# with confidence "low". To be set on the 50-question run and recorded in EVALUATION.md. On the
# 25-question run, Q017's correct top-1 scores 0.653 and Q025 (no answer) 0.626: the zone just
# above THRESHOLD is where the system cannot tell right from wrong.
LOW_CONFIDENCE_BELOW = 0.70

NO_ANSWER = "no_adequate_answer"

# Handbook text for the chat (retrieve_with_text). Many definitions ("What is lift?") are in a paragraph
# that cites no figure, so the figure search alone cannot find them. No score separates good from bad
# text matches (0.66 for a right one, 0.73 for a wrong one): this limit only drops what is far away, and
# the LLM must then cite the passage or the question stays unanswered (backend/chat.py).
# The scores are those of bge-small, used here even when EMBEDDING_MODEL ranks the figures with another model.
TEXT_THRESHOLD = 0.65
TEXT_PASSAGES = 3
# A figure can match well and be about something else ("privileges of a recreational pilot" finds the private
# pilot's figure). When a clearly good text scores this much more than the best figure, both with bge-small, the
# LLM gets the text at once. On 68 questions (27 Dec 2026) most misleading figures were 0.06 to 0.20 behind, and the
# right figures of the 50-question set less than 0.04 behind, except Q008 (0.058) and Q027 (0.071).
TEXT_LEAD = 0.05
TEXT_ID = 1_000_000_000      # the id of a text source = TEXT_ID + chunks.id, never the id of a figure

# P7-57: (THRESHOLD, LOW_CONFIDENCE_BELOW) of each API model, set on the 50-question run of that model
# and recorded in EVALUATION.md. None = not calibrated yet: RETRIEVAL_THRESHOLD and
# RETRIEVAL_LOW_CONFIDENCE (environment or .env) must then be given (0 = answer everything, to
# collect the scores of a first evaluation run).
MODEL_THRESHOLDS = {
    # PROVISIONAL, set on run 2026-11-13-gemini (thresholds 0, EVALUATION 4.2), the same 50 questions they
    # are tested on. All scope top-1: highest no-answer 0.652 (Q025), then 0.639 (Q047); lowest correct
    # answerable 0.645 (Q005, Q027). Below 0.64 = no answer; 0.64-0.66 = low confidence (Q025 lands
    # there, and the P7-50 rule turns an LLM refusal on it into "no answer").
    "gemini-embedding-001": (0.64, 0.66),
    # PROVISIONAL, set on the same 50 questions (27 Dec, whole passages). Trick questions score at most 0.477
    # (Q025); real ones at least 0.480, except Q017 with 0.400. Below 0.39 = no answer, 0.39-0.48 = low
    # confidence: the LLM then decides, and its refusal becomes "no answer" (P7-50 rule).
    "text-embedding-3-small": (0.39, 0.48),
}


@dataclass
class Index:
    # database figure id -> dict: figure_number, caption, image_path, passage, printed_page,
    # handbook_id, handbook (title). Provenance is per figure: one index holds several handbooks.
    documents: dict
    dsn: str         # how rank() reaches the database


# One row per searchable figure; the passage is the first citing paragraph (position 0).
# The page the figure is on gives the stored page image and the source PDF link (UC-07, P7-47).
DESCRIBE_SQL = """
    SELECT f.id, f.figure_number, f.caption, f.image_path, f.printed_page, f.handbook, f.document_id,
           (SELECT r.text FROM searchable_figure_refs r WHERE r.figure_id = f.id AND r.position = 0),
           f.pdf_page, p.image_path, p.source_url, f.thumbnail_path,
           (SELECT s.description FROM searchable_figure_descriptions s WHERE s.id = f.id)
    FROM searchable_figures f
    LEFT JOIN searchable_pages p ON p.document_id = f.document_id AND p.pdf_index = f.pdf_page
    ORDER BY f.id"""

# Score = 1 - cosine distance. The id breaks ties so the order is always the same.
# handbooks = a list of document ids such as ["FAA-H-8083-15B"], or NULL for all handbooks.
RANK_SQL = """
    SELECT id, 1 - (embedding <=> %(q)s) AS score
    FROM searchable_figures
    WHERE %(handbooks)s::text[] IS NULL OR document_id = ANY(%(handbooks)s::text[])
    ORDER BY embedding <=> %(q)s, id
    LIMIT %(k)s"""

# Same as RANK_SQL, on the CLIP image vectors (P7-30). Reads the view, never the table (BR-001).
IMAGE_RANK_SQL = """
    SELECT id, 1 - (embedding <=> %(q)s) AS score
    FROM searchable_figure_images
    WHERE model = %(model)s
      AND (%(handbooks)s::text[] IS NULL OR document_id = ANY(%(handbooks)s::text[]))
    ORDER BY embedding <=> %(q)s, id
    LIMIT %(k)s"""

# The chunks nearest to the question that cite at least one figure (P7-30). Reads the view (BR-001).
# The question vector is the bge one, with the same query prefix: chunks were embedded with bge-small.
CHUNK_RANK_SQL = """
    SELECT document_id, figure_mentions, 1 - (embedding <=> %(q)s) AS score
    FROM searchable_chunks
    WHERE cardinality(figure_mentions) > 0
      AND (%(handbooks)s::text[] IS NULL OR document_id = ANY(%(handbooks)s::text[]))
    ORDER BY embedding <=> %(q)s, id
    LIMIT %(k)s"""

# P7-57: the same three queries on the vectors of an API model (010_text_embeddings.sql).
RANK_SQL_API = """
    SELECT id, 1 - (embedding <=> %(q)s) AS score
    FROM searchable_figure_text
    WHERE model = %(model)s
      AND (%(handbooks)s::text[] IS NULL OR document_id = ANY(%(handbooks)s::text[]))
    ORDER BY embedding <=> %(q)s, id
    LIMIT %(k)s"""

CHUNK_RANK_SQL_API = """
    SELECT document_id, figure_mentions, 1 - (embedding <=> %(q)s) AS score
    FROM searchable_chunk_text
    WHERE model = %(model)s AND cardinality(figure_mentions) > 0
      AND (%(handbooks)s::text[] IS NULL OR document_id = ANY(%(handbooks)s::text[]))
    ORDER BY embedding <=> %(q)s, id
    LIMIT %(k)s"""

TEXT_SCORE_SQL_API = """
    SELECT id, 1 - (embedding <=> %(q)s) AS score
    FROM searchable_figure_text
    WHERE model = %(model)s AND id = ANY(%(ids)s::bigint[])"""

# Text similarity of given figures: a figure brought in by the image list only still needs its
# text score for the threshold and for display.
TEXT_SCORE_SQL = """
    SELECT id, 1 - (embedding <=> %(q)s) AS score
    FROM searchable_figures
    WHERE id = ANY(%(ids)s::bigint[])"""


def connect(dsn, autocommit=False):
    """A connection with the pgvector type. autocommit: for a single SELECT (see backend/dbpool.py)."""
    return dbpool.connection(dsn, autocommit=autocommit, vector=True)


def load_index_from(dsn, image_root=None):
    """Describe every searchable figure (no vectors: the database does the ranking).

    image_root: folder of the image files (default data/extracted); tests pass their own."""
    image_root = Path(image_root) if image_root else ROOT / "data" / "extracted"
    with connect(dsn) as conn:
        rows = conn.execute(DESCRIBE_SQL).fetchall()
    documents = {}
    for (fid, number, caption, image_key, printed_page, handbook, handbook_id, passage,
         pdf_page, page_key, source_url, thumb_key, description) in rows:
        page_image = image_root / page_key if page_key else None
        thumbnail = image_root / thumb_key if thumb_key else None
        documents[fid] = {
            "figure_number": number,
            "caption": caption,
            # image_path is a relative key such as FAA-H-8083-15B/figures/4-12.png
            "image_path": image_root / image_key,
            "passage": passage or "",
            # what the drawing shows, only when an Admin approved it (017)
            "description": description or "",
            "printed_page": printed_page,
            "handbook_id": handbook_id,
            "handbook": handbook,
            "pdf_page": pdf_page,
            # None when the page was not rendered: "View source" then says so (UC-07 A1)
            "page_image_path": page_image if page_image and page_image.is_file() else None,
            "source_url": source_url,
            # NFR-001: small WebP shown first; None when make_thumbnails.py has not run
            "thumbnail_path": thumbnail if thumbnail and thumbnail.is_file() else None,
        }
    return Index(documents, dsn)


@lru_cache(maxsize=1)
def load_index():
    """The index for the configured database. Read once; restart after loading a new handbook."""
    return load_index_from(connection_string())


@lru_cache(maxsize=1)
def _model():
    return load_model(MODEL_NAME)


# Set only inside retrieve() when the API model failed: that one search uses bge-small instead.
_model_override = contextvars.ContextVar("text_model_override", default=None)

# Question vectors of an API model already asked, kept on disk (data/ is not in Git): the free tiers
# limit the requests per day, and the evaluation asks the same 50 questions again and again.
# None = no cache (tests/conftest.py sets None, so tests never read or write it).
QUERY_CACHE = ROOT / "data" / "cache" / "query_embeddings.jsonl"
_query_cache = None


def text_model():
    """The text embedding model of this search (EMBEDDING_MODEL; default bge-small). See backend/embedding.py."""
    return _model_override.get() or embedding.configured_model()


def _cache():
    global _query_cache
    if _query_cache is None:
        _query_cache = {}
        if QUERY_CACHE is not None and QUERY_CACHE.exists():
            for line in QUERY_CACHE.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    item = json.loads(line)
                    _query_cache[(item["model"], item["text"])] = item["vector"]
    return _query_cache


def _api_query_vector(model, query):
    import numpy as np
    key = (model, query)
    if QUERY_CACHE is not None and key in _cache():
        return np.asarray(_cache()[key], dtype=np.float32)
    vector = embedding.embed_api(model, [query], "query")[0]
    if QUERY_CACHE is not None:
        _cache()[key] = vector.tolist()
        QUERY_CACHE.parent.mkdir(parents=True, exist_ok=True)
        with open(QUERY_CACHE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "text": query, "vector": vector.tolist()}) + "\n")
    return vector


def embed_query(query):
    model = text_model()
    if embedding.is_api_model(model):
        return _api_query_vector(model, query)
    return embed_local(query)


def embed_local(query):
    """bge-small, whatever EMBEDDING_MODEL is: every chunk always has this vector (text_sources)."""
    return _model().encode([QUERY_PREFIX + query], normalize_embeddings=True)[0]


def thresholds(model=None):
    """(no-answer threshold, low-confidence limit) of the text model. bge-small: THRESHOLD and
    LOW_CONFIDENCE_BELOW above. API model: MODEL_THRESHOLDS, or RETRIEVAL_THRESHOLD and
    RETRIEVAL_LOW_CONFIDENCE when given (they win, so a new value can be tried without editing code)."""
    model = model or text_model()
    if not embedding.is_api_model(model):
        return THRESHOLD, LOW_CONFIDENCE_BELOW
    given = (embedding.setting("RETRIEVAL_THRESHOLD"), embedding.setting("RETRIEVAL_LOW_CONFIDENCE"))
    if all(given):
        return float(given[0]), float(given[1])
    if MODEL_THRESHOLDS.get(model) is None:
        raise ValueError(f"no thresholds for {model} yet: set RETRIEVAL_THRESHOLD and "
                         "RETRIEVAL_LOW_CONFIDENCE in .env (0 and 0 for a first evaluation run)")
    return MODEL_THRESHOLDS[model]


def _text_sql(local_sql, api_sql, params):
    """The SQL and parameters for the configured text model, and the model name."""
    model = text_model()
    if embedding.is_api_model(model):
        return api_sql, dict(params, model=model), model
    return local_sql, params, model


def retrieval_mode(environ=None, env_file=None):
    """RETRIEVAL_MODE from the environment, else .env, else "text". An unknown value stops."""
    environ = os.environ if environ is None else environ
    mode = environ.get("RETRIEVAL_MODE") or read_env_file(env_file or ROOT / ".env").get("RETRIEVAL_MODE")
    mode = (mode or DEFAULT_MODE).strip().lower()
    if mode not in MODES:
        raise ValueError(f"RETRIEVAL_MODE must be one of {MODES}, got {mode!r}")
    return mode


@lru_cache(maxsize=1)
def _image_model():
    return load_model(IMAGE_MODEL_NAME)


def embed_image_query(query):
    """The question as a CLIP vector (comparable with the figure images)."""
    words = query.split()[:CLIP_MAX_WORDS]
    return _image_model().encode([" ".join(words)], normalize_embeddings=True)[0]


def rank(index, query_vector, k, handbooks=None):
    """(figure id, score) of the k best searchable figures, best first. Done by the database.

    handbooks: optional list of handbook (document) ids to search in; None = all handbooks."""
    handbooks = list(handbooks) if handbooks is not None else None
    sql, params, model = _text_sql(RANK_SQL, RANK_SQL_API, {"q": query_vector, "k": k, "handbooks": handbooks})
    with connect(index.dsn, autocommit=True) as conn:
        rows = conn.execute(sql, params).fetchall()
    if not rows and embedding.is_api_model(model) and index.documents:
        # A silent empty list would look like "no answer" for every question and spoil a run.
        raise RuntimeError(f"no {model} embedding in the database: run python ingestion/embed_text.py {model}")
    return [(int(fid), float(score)) for fid, score in rows]


def rank_image(index, image_query_vector, k, handbooks=None):
    """(figure id, CLIP score) of the k figures whose IMAGE is nearest to the question, best first.

    Stops with a clear message when no image embedding exists: a silent empty list would make the
    joint mode quietly equal to the text mode and spoil an evaluation run."""
    handbooks = list(handbooks) if handbooks is not None else None
    with connect(index.dsn, autocommit=True) as conn:
        rows = conn.execute(IMAGE_RANK_SQL, {"q": image_query_vector, "k": k, "handbooks": handbooks,
                                             "model": IMAGE_MODEL_NAME}).fetchall()
    if not rows:
        raise RuntimeError("no image embedding in the database: run python ingestion/embed_images.py")
    return [(int(fid), float(score)) for fid, score in rows]


def figures_from_chunks(chunk_rows, index):
    """[(figure id, score)] from chunks, best first. chunk_rows = (handbook id, figure numbers, score).

    A figure takes the score of the BEST chunk that cites it. A mention that is not a stored figure
    of that handbook is ignored (it cannot be shown). Ties: smaller figure id first."""
    lookup = {(d["handbook_id"], d["figure_number"]): fid for fid, d in index.documents.items()}
    best = {}
    for handbook_id, mentions, score in chunk_rows:
        for number in mentions:
            fid = lookup.get((handbook_id, number))
            if fid is not None and score > best.get(fid, float("-inf")):
                best[fid] = score
    return sorted(best.items(), key=lambda item: (-item[1], item[0]))


def rank_chunks(index, query_vector, k, handbooks=None):
    """The figures cited by the k chunks nearest to the question: [(figure id, chunk score)]."""
    handbooks = list(handbooks) if handbooks is not None else None
    sql, params, _model_name = _text_sql(CHUNK_RANK_SQL, CHUNK_RANK_SQL_API,
                                         {"q": query_vector, "k": k, "handbooks": handbooks})
    with connect(index.dsn, autocommit=True) as conn:
        rows = conn.execute(sql, params).fetchall()
    return figures_from_chunks(rows, index)


def text_scores(index, query_vector, ids):
    """{figure id: text similarity} for the given ids."""
    if not ids:
        return {}
    sql, params, _model_name = _text_sql(TEXT_SCORE_SQL, TEXT_SCORE_SQL_API, {"q": query_vector, "ids": list(ids)})
    with connect(index.dsn, autocommit=True) as conn:
        rows = conn.execute(sql, params).fetchall()
    return {int(fid): float(score) for fid, score in rows}


def fuse_rrf(ranked_lists, k, rrf_k=RRF_K):
    """Reciprocal Rank Fusion of several rankings: [(figure id, fused score)], best first, k of them.

    Only the RANKS are used, never the scores, so a text cosine and a CLIP cosine (different scales)
    can be combined. A figure in both lists adds both terms. Ties: smaller figure id first."""
    fused = {}
    for ranked in ranked_lists:
        for position, (fid, _score) in enumerate(ranked, start=1):
            fused[fid] = fused.get(fid, 0.0) + 1.0 / (rrf_k + position)
    return sorted(fused.items(), key=lambda item: (-item[1], item[0]))[:k]


def rank_query(index, query, query_vector, k, handbooks=None, mode=None, reformulated=None):
    """The ranking used by retrieve() and by the evaluation, for the chosen mode.

    Returns (ranked, best_text_score): ranked = [(figure id, TEXT similarity)] in the order of the
    mode; best_text_score = the text similarity of the best TEXT match (for the threshold).
    query_vector is the vector of the question with the configured text model (the evaluation computes it once).
    reformulated: the rewritten question ("reformulated" mode only); None = use the original only."""
    mode = mode or retrieval_mode()
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    if mode == "text":
        ranked = rank(index, query_vector, k, handbooks)
        return ranked, (ranked[0][1] if ranked else None)
    text_ranked = rank(index, query_vector, CANDIDATES, handbooks)
    best_text = text_ranked[0][1] if text_ranked else None
    if mode == "reformulated":
        if not reformulated:
            return text_ranked[:k], best_text
        # best_text stays the one of the ORIGINAL question: a rewrite can reorder the figures,
        # it can never turn a question without an answer into an answered one.
        rewritten = rank(index, embed_query(reformulated), CANDIDATES, handbooks)
        order = fuse_rrf([text_ranked, rewritten], k)
    elif mode in ("image", "joint"):
        image_ranked = rank_image(index, embed_image_query(query), CANDIDATES if mode == "joint" else k,
                                  handbooks)
        order = (fuse_rrf([text_ranked, image_ranked], k) if mode == "joint" else image_ranked[:k])
    else:
        passage_ranked = rank_chunks(index, query_vector, CHUNK_CANDIDATES, handbooks)
        order = (fuse_rrf([text_ranked, passage_ranked], k) if mode == "hybrid" else passage_ranked[:k])
    known = dict(text_ranked)
    missing = [fid for fid, _ in order if fid not in known]
    known.update(text_scores(index, query_vector, missing))
    return [(fid, known[fid]) for fid, _ in order if fid in known], best_text


def retrieve(query, k=5, index=None, query_vector=None, handbooks=None, mode=None, reformulated=None):
    """Top-k figures for a question, or {"results": [], "reason": "no_adequate_answer"}.

    When figures are returned, "confidence" is "high", or "low" when the best score is below
    LOW_CONFIDENCE_BELOW (FR-002: a low-confidence match is shown with a visible notice).

    handbooks: optional list of handbook ids to search in (default None = all handbooks). The
    threshold is applied to the best score inside that selection.

    index and query_vector can be passed in (tests do); by default they are loaded.
    mode: "text", "image", "joint", "passages", "hybrid" or "reformulated"; None = RETRIEVAL_MODE.
    reformulated: the rewritten question for the "reformulated" mode (the evaluation passes it).
    When it is None in that mode, the LLM is asked here, but only if the ORIGINAL question passes
    the threshold: a question refused anyway costs no LLM call. "score" is always the text
    similarity, and the threshold is applied to the best TEXT match in every mode.
    """
    index = index or load_index()
    if query_vector is None:
        try:
            query_vector = embed_query(query)
        except embedding.EmbeddingError as exc:
            if _model_override.get() is not None or not embedding.is_api_model(text_model()):
                raise
            # NFR reliability: the API model is down or out of quota. This search uses the bge-small
            # vectors still stored in the database, with bge's thresholds, instead of failing.
            logging.getLogger("uvicorn.error").warning("embedding API failed (%s): this search uses %s",
                                                       exc, embedding.LOCAL_MODEL)
            token = _model_override.set(embedding.LOCAL_MODEL)
            try:
                found = retrieve(query, k, index, None, handbooks, mode, reformulated)
            finally:
                _model_override.reset(token)
            return dict(found, embedding_fallback=embedding.LOCAL_MODEL)
    mode = mode or retrieval_mode()
    if mode == "reformulated" and reformulated is None:
        reformulated = _live_reformulation(index, query, query_vector, handbooks)
    ranked, best_text = rank_query(index, query, query_vector, k, handbooks, mode, reformulated)
    threshold, low_below = thresholds()
    if not ranked or best_text is None or best_text < threshold:
        return {"results": [], "reason": NO_ANSWER}
    results = []
    for i, score in ranked:
        d = index.documents[i]
        results.append({
            "id": i,                           # database id: unique across handbooks, the stable id
            "figure_id": d["figure_number"],   # printed number ("3-1"), for display only
            "caption": d["caption"],
            "image_url": f"/figures/{i}/image",
            "passage": d["passage"],
            "description": d.get("description", ""),
            "handbook_id": d["handbook_id"],
            "handbook": d["handbook"],
            "printed_page": d["printed_page"],
            "score": score,
            # UC-07 "View source": stored image of the page, and the FAA PDF opened at that page
            "page_image_url": f"/figures/{i}/page-image" if d.get("page_image_path") else None,
            # NFR-001: compressed thumbnail first; image_url is the full-size image, loaded on request
            "thumbnail_url": f"/figures/{i}/thumbnail" if d.get("thumbnail_path") else None,
            "source_pdf_url": (f"{d['source_url']}#page={d['pdf_page']}"
                               if d.get("source_url") and d.get("pdf_page") else None),
        })
    confidence = "low" if best_text < low_below else "high"
    return {"results": results, "reason": None, "confidence": confidence}


TEXT_SQL = """
    SELECT c.id, c.heading_path, c.chapter, c.text, c.printed_pages, c.document_id, c.handbook,
           1 - (c.embedding <=> %(q)s) AS score, p.image_path, p.source_url, p.pdf_index
    FROM searchable_chunks c
    LEFT JOIN searchable_pages p ON p.document_id = c.document_id AND p.pdf_index = c.pdf_pages[1]
    ORDER BY c.embedding <=> %(q)s, c.id
    LIMIT %(k)s"""

# The sections whose heading (two words or more, without "the") is in the question, and their texts.
NAMED_SECTIONS = """
        FROM unnest(c.heading_path) h,
             LATERAL (SELECT regexp_replace(btrim(regexp_replace(lower(h), '[^a-z0-9]+', ' ', 'g')), '^(the|a|an) ', '') AS name) n
        WHERE n.name LIKE '%% %%' AND strpos(%(words)s, ' ' || n.name || ' ') > 0"""
NAMED_SQL = f"SELECT DISTINCT s.name FROM searchable_chunks c, LATERAL (SELECT n.name {NAMED_SECTIONS}) s"
NAMED_TEXT_SQL = TEXT_SQL.replace("    ORDER BY", f"    WHERE EXISTS (SELECT 1 {NAMED_SECTIONS})\n    ORDER BY")


def _heading(headings, chapter):
    """What a text passage is about. A heading such as "Privileges:" exists for every pilot certificate and
    says nothing alone, so its parent comes first: "Sport Pilot, Privileges"."""
    if not headings:
        return "Handbook text"
    if chapter == "G":
        return f"Glossary, {headings[-1]}"
    if headings[-1].endswith(":") and len(headings) > 1:
        return f"{headings[-2].rstrip(':')}, {headings[-1].rstrip(':')}"
    return headings[-1]


def text_sources(query, k=TEXT_PASSAGES, index=None):
    """The handbook passages nearest to the question, in the shape of a retrieve() result with
    kind "text": no figure, the heading as caption."""
    return _texts(TEXT_SQL, {"q": embed_local(query), "k": k}, index, TEXT_THRESHOLD)


def _words(text):
    """Lower-case words with one space around each, to look for whole phrases."""
    return f" {re.sub('[^a-z0-9]+', ' ', text.lower()).strip()} "


def named_sections(query, index=None):
    """The handbook sections the question names: "Can a sport pilot fly at night?" -> {"sport pilot"}."""
    with connect((index or load_index()).dsn, autocommit=True) as conn:
        return {name for (name,) in conn.execute(NAMED_SQL, {"words": _words(query)})}


def named_text_sources(query, k=TEXT_PASSAGES, index=None):
    """The nearest passages of the handbook sections the question names, whatever their score: "Can a sport pilot
    fly at night?" is nearer to every text about night than to the "Sport Pilot" section that answers it."""
    return _texts(NAMED_TEXT_SQL, {"q": embed_local(query), "k": k, "words": _words(query)}, index)


def _texts(sql, params, index=None, least=-1.0):
    index = index or load_index()
    with connect(index.dsn, autocommit=True) as conn:
        rows = conn.execute(sql, params).fetchall()
    out = []
    for cid, headings, chapter, text, pages, handbook_id, handbook, score, page_image, source_url, pdf_page in rows:
        if score < least:
            continue
        out.append({
            "id": TEXT_ID + cid, "kind": "text", "figure_id": None, "caption": _heading(headings, chapter), "passage": text,
            "handbook_id": handbook_id, "handbook": handbook, "score": float(score),
            "printed_page": pages[0] if len(pages) == 1 else f"{pages[0]} to {pages[-1]}" if pages else "not numbered",
            "image_url": None, "thumbnail_url": None,
            "page_image_url": f"/figures/{TEXT_ID + cid}/page-image" if page_image else None,
            "source_pdf_url": f"{source_url}#page={pdf_page}" if source_url and pdf_page else None,
        })
    return out


def figure_score_like_text(query, ids):
    """Best bge-small score of these figures: the only one that can be compared with a text's score, whatever
    model ranked the figures."""
    with connect(load_index().dsn, autocommit=True) as conn:
        rows = conn.execute(TEXT_SCORE_SQL, {"q": embed_local(query), "ids": ids}).fetchall()
    return max((float(score) for _, score in rows), default=0.0)


def retrieve_with_text(query, k=5):
    """retrieve(), plus "text" = text_sources() when no figure is a clearly good match, or when a clearly good
    text beats the best figure by TEXT_LEAD, or when the question names a handbook section that no found figure
    mentions and a text is nearer than the figures ("Can a recreational pilot fly at night?" finds figures about
    night only). Otherwise "more_text" is a function that returns the texts of the
    sections the question names, then the clearly good ones: the chat calls it only when the figures gave no answer.
    The figures, the reason and the confidence are those of retrieve(): /search and the evaluation do not change."""
    found = retrieve(query, k)
    if found.get("confidence") == "high":
        texts = text_sources(query)
        good = [t for t in texts if t["score"] >= LOW_CONFIDENCE_BELOW]
        lead = texts[0]["score"] - figure_score_like_text(query, [r["id"] for r in found["results"]]) if texts else -1.0
        if good and lead >= TEXT_LEAD:
            return dict(found, text=good)
        sections = named_sections(query)

        def more_text():
            named = named_text_sources(query) if sections else []
            return named + [t for t in good if t["id"] not in {n["id"] for n in named}]
        figures = _words(" ".join(f"{r['caption']} {r['passage']}" for r in found["results"]))
        # lead > 0: the right figure can say "FDS" for "Flight Director System (FDS)"; it must stay the large one.
        if lead > 0 and sections and not any(f" {name} " in figures for name in sections):
            return dict(found, text=more_text())
        return dict(found, more_text=more_text)
    # Figures found, but a weak match: a weak text next to them made two symptom answers worse (Q031,
    # Q032), so only a clearly good text is added.
    least = LOW_CONFIDENCE_BELOW if found["results"] else TEXT_THRESHOLD
    return dict(found, text=[t for t in text_sources(query) if t["score"] >= least])


def _live_reformulation(index, query, query_vector, handbooks):
    """The rewritten question for a live search, or None (refused anyway, or the LLM failed)."""
    first = rank(index, query_vector, 1, handbooks)
    if not first or first[0][1] < thresholds()[0]:
        return None
    from backend.reformulate import reformulate   # here: backend.reformulate imports this module
    prompt = os.environ.get("REFORMULATE_PROMPT") or read_env_file(ROOT / ".env").get("REFORMULATE_PROMPT") or "v1"
    return reformulate(query, prompt.strip())["text"]


def image_path_for(figure_id):
    """Image file of a figure by DATABASE id, or None if the id is not in the index.

    The printed number ("3-1") is not an id: it exists in every handbook. The path comes from the
    index, never from the text of the URL."""
    d = _figure(figure_id)
    return d["image_path"] if d and d["image_path"].is_file() else None


def page_image_path_for(figure_id):
    """Stored image of the page a figure is on (UC-07), by DATABASE id; None if unknown or not rendered."""
    if str(figure_id).isascii() and str(figure_id).isdigit() and int(figure_id) > TEXT_ID:
        return _page_of_text(int(figure_id) - TEXT_ID)
    d = _figure(figure_id)
    path = d.get("page_image_path") if d else None
    return path if path and path.is_file() else None


def _page_of_text(chunk_id):
    if chunk_id >= TEXT_ID:
        return None
    with connect(load_index().dsn, autocommit=True) as conn:
        row = conn.execute("""SELECT p.image_path FROM searchable_chunks c JOIN searchable_pages p
                              ON p.document_id = c.document_id AND p.pdf_index = c.pdf_pages[1]
                              WHERE c.id = %s""", (chunk_id,)).fetchone()
    path = ROOT / "data" / "extracted" / row[0] if row and row[0] else None
    return path if path and path.is_file() else None


def thumbnail_path_for(figure_id):
    """Thumbnail of a figure (NFR-001), by DATABASE id; None if unknown or not made."""
    d = _figure(figure_id)
    path = d.get("thumbnail_path") if d else None
    return path if path and path.is_file() else None


def _figure(figure_id):
    """The index entry of a DATABASE id given as int or digit string, else None (never a path)."""
    if isinstance(figure_id, str) and figure_id.isascii() and figure_id.isdigit():
        figure_id = int(figure_id)
    if not isinstance(figure_id, int) or isinstance(figure_id, bool):
        return None
    return load_index().documents.get(figure_id)
