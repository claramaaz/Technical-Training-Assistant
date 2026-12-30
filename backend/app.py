"""FastAPI app: POST /login, POST /chat, POST /ratings, GET /admin/analytics, GET /admin/coverage, GET /admin/qa, GET /admin/bad-answers, POST /admin/bad-answers/{query_id}/{user_id}/handled, GET /admin/figures/{id}, POST /admin/figures/{id}/review, POST/GET /admin/documents, GET /admin/ingestion-jobs/{id}, POST /flags, GET /admin/flags, POST /admin/flags/{id}/dismiss, POST /logout, GET /me, GET /admin/ping, GET /search, GET /answer, GET /figures/{id}/image, GET /figures/{id}/thumbnail,
GET /figures/{id}/page-image, GET /health,
and the React page at /
(the built files in frontend/dist; create them with: cd frontend && npm run build).

Run from the repository root:   python -m uvicorn backend.app:app
Login (P7-35, backend/auth.py): every route except /health, /login, /logout and the page itself
needs a logged-in user (401 otherwise); /admin/* also needs the Admin role (403 otherwise). Every question to /search and /answer is written to query_log (FR-007, backend/query_log.py).
At start-up, warm_up() loads the embedding model and the figure index, so the first learner after a
(re)start does not wait for them (NFR-001; the query log showed 30.6 s for the first question without it).
"""
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import account, analytics, auth, conversations, coverage, dbpool, documents, embedding, flags, ingest_jobs, passages, qa, ratings, retrieval
from backend.answer import generate_answer
from backend.chat import chat_turn
from backend.query_log import elapsed_ms, log_query
from backend.retrieval import image_path_for, page_image_path_for, retrieve, thumbnail_path_for

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

log = logging.getLogger("uvicorn.error")  # shown in the uvicorn terminal


def warm_up():
    """Load the figure index and the embedding model once, before the first question.

    Returns True when both are ready. If the database is down, it only logs a warning and
    returns False: the server still starts (/health answers) and the first question loads them."""
    start = time.perf_counter()
    try:
        retrieval.load_index()          # cached (lru_cache): later calls reuse it
        retrieval.embed_query("warm-up")  # loads the model (cached) and runs one encoding
        retrieval.embed_local("warm-up")  # the handbook text of the chat, when embed_query uses an API
        if retrieval.retrieval_mode() != "text":
            retrieval.embed_image_query("warm-up")  # P7-30: the CLIP model too, in image/joint mode
    except Exception as exc:
        log.warning("warm-up failed (%s): %s", type(exc).__name__, exc)
        return False
    log.info("warm-up done in %d ms: model and index loaded", elapsed_ms(start))
    return True


def close_interrupted_jobs():
    """P7-54: an ingestion job cut by a restart can never finish; mark it failed so the admin sees it."""
    try:
        count = ingest_jobs.mark_interrupted()
    except Exception as exc:
        log.warning("could not check the ingestion jobs (%s): %s", type(exc).__name__, exc)
        return
    if count:
        log.warning("%d ingestion job(s) were interrupted by the restart and marked failed", count)


@asynccontextmanager
async def lifespan(app):
    try:
        dbpool.start(retrieval.connection_string())   # before warm_up(): the first question finds an open connection
    except (Exception, SystemExit) as exc:            # .env incomplete: warm_up() reports it
        log.warning("no connection pool (%s)", type(exc).__name__)
    warm_up()
    close_interrupted_jobs()
    yield
    dbpool.stop()


app = FastAPI(title="Technical Training Assistant", lifespan=lifespan)
app.include_router(account.router)   # profile, password, two-step login
app.include_router(conversations.router)   # saved chats
app.include_router(documents.router)   # Word and Excel files

# JS and CSS files of the build. Mounted only if the build exists, so the API still starts without it.
if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/health")
def health():
    return {"status": "ok"}


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


@app.post("/login")
def login(body: LoginBody, request: Request, response: Response):
    attempt = (body.email.strip().lower(), account.client_address(request))
    account.login_limit.check(attempt)
    user = auth.authenticate(body.email, body.password)
    if user is None:
        # UC-05 A1: one generic message, so it does not say whether the email exists.
        raise HTTPException(status_code=401, detail="Wrong email or password")
    account.login_limit.clear(attempt)
    if user.get("mfa"):                 # no session yet: POST /login/mfa asks for the code
        return {"mfa_required": True, "mfa_token": auth.make_mfa_token(user)}
    token = account.start_session(response, user)
    # The token is also returned for scripts and API clients (Authorization: Bearer).
    # The React page does not store it: it relies on the httpOnly cookie.
    return {"email": user["email"], "role": user["role"], "access_token": token, "token_type": "bearer"}


@app.post("/logout")
def logout(response: Response):
    account.end_session(response)
    return {"status": "logged out"}


@app.get("/me")
def me(user=Depends(auth.current_user)):
    return {"email": user["email"], "role": user["role"]}


@app.get("/admin/ping")
def admin_ping(user=Depends(auth.require_admin)):
    # Placeholder admin route proving the server-side role check (BR-003) until the admin
    # screens exist (week 5+). A Learner gets 403 here.
    return {"status": "ok", "role": user["role"]}


class FlagBody(BaseModel):
    figure_id: int = Field(ge=1)                      # the database id of a returned figure
    query: str = Field(min_length=1, max_length=500)  # the question it was returned for
    reason: str | None = Field(default=None, max_length=500)


@app.post("/flags", status_code=201)
def flag_figure(body: FlagBody, response: Response, user=Depends(auth.current_user)):
    # UC-03: a Learner (or Admin) reports a returned figure as wrong; it goes to the QA queue.
    query = body.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="query must not be blank")
    result = flags.save_flag(body.figure_id, user["id"], query, flags.clean_reason(body.reason))
    if result == flags.UNKNOWN_FIGURE:
        raise HTTPException(status_code=404, detail="figure not found")
    if result == flags.UNKNOWN_USER:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if result == flags.DUPLICATE:          # UC-03 A1: already reported, nothing new stored
        response.status_code = 200
        return {"status": "already_reported"}
    return {"status": "reported"}


@app.get("/admin/flags")
def admin_flags(user=Depends(auth.require_admin)):
    # The open reports for the QA queue page (FR-003). Admins only (403 for a Learner).
    return {"flags": flags.open_flags()}


class DismissBody(BaseModel):
    all_for_figure: bool = False    # also close the other open reports of the same figure


@app.post("/admin/flags/{flag_id}/dismiss")
def admin_dismiss_flag(flag_id: int, body: DismissBody | None = None, user=Depends(auth.require_admin)):
    # UC-04: the Admin checked the figure and it is right: the report leaves the QA queue (kept in the
    # table as resolved / dismissed, with who and when). Admins only (403 for a Learner).
    count = flags.dismiss_flag(flag_id, user["id"], all_for_figure=bool(body and body.all_for_figure))
    if count == 0:
        raise HTTPException(status_code=404, detail="report not found or already closed")
    return {"status": "dismissed", "count": count}


@app.get("/search", dependencies=[Depends(auth.current_user)])
def search(q: str = Query(..., min_length=1, max_length=500), k: int = Query(5, ge=1, le=20)):
    if not q.strip():
        raise HTTPException(status_code=422, detail="q must not be blank")
    query, start = q.strip(), time.perf_counter()
    try:
        found = retrieve(query, k)
    except Exception as exc:
        log_query("search", query, elapsed_ms(start), error=exc)
        raise
    log_query("search", query, elapsed_ms(start), found=found)
    return found


@app.get("/answer", dependencies=[Depends(auth.current_user)])
def answer(q: str = Query(..., min_length=1, max_length=500), k: int = Query(5, ge=1, le=20)):
    if not q.strip():
        raise HTTPException(status_code=422, detail="q must not be blank")
    query, start = q.strip(), time.perf_counter()
    try:
        found = retrieve(query, k)
        answer_ = generate_answer(query, passages.complete_results(found["results"]), found["reason"],
                                  confidence=found.get("confidence"))
        if answer_["mode"] == "no_answer" and found["results"]:
            # The LLM found no passage about the question on a low-confidence match (answer.py, rule 4).
            # FR-002 / UC-02 A1: show no weak match, and count the question as unanswered (FR-007).
            found = {"results": [], "reason": retrieval.NO_ANSWER}
    except Exception as exc:
        log_query("answer", query, elapsed_ms(start), error=exc)
        raise
    log_query("answer", query, elapsed_ms(start), found=found, answer_mode=answer_.get("mode"))
    body = {"answer": answer_, "results": found["results"]}
    if "confidence" in found:          # same rule as /search: only present when figures are returned
        body["confidence"] = found["confidence"]
    return body


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)  # earlier turns, oldest first
    k: int = Field(5, ge=1, le=20)
    conversation_id: UUID | None = None    # the saved chat this message belongs to; None = not saved


@app.post("/chat")
def chat(body: ChatBody, user=Depends(auth.current_user)):
    # P7-51 (supervisor, 13 Nov 2026): cumulative RAG chat. The browser sends the conversation so far
    # with every message, so follow-up questions work. See backend/chat.py for the 4 steps.
    message = body.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="message must not be blank")
    if body.conversation_id and not conversations.begin(body.conversation_id, user["id"], message):
        raise HTTPException(status_code=404, detail="This chat no longer exists.")
    start = time.perf_counter()
    try:
        history = [m.model_dump() for m in body.history]
        document = documents.from_chat(message, history, user, body.conversation_id)   # "make me a quiz on flaps"
        if document:
            turn = document
        else:
            reported = flags.hidden_for(user["id"])     # "Wrong figure": hidden until an Admin decides
            turn = chat_turn(message, history, body.k, **({"exclude": reported} if reported else {}))
    except Exception as exc:
        log_query("chat", message, elapsed_ms(start), error=exc)
        raise
    if document is None and turn["answer"]["mode"] == "chat":
        turn["query_id"] = None     # "hello" is not a question: not in the analytics, nothing to rate
        if body.conversation_id:
            turn["saved"] = conversations.save_turn(body.conversation_id, message, turn)
        return turn
    found = {"results": turn["results"], "reason": turn["reason"]}
    if "confidence" in turn:
        found["confidence"] = turn["confidence"]
    # query_id: the row of this question in query_log, so the page can send a good / bad rating for
    # this answer (P7-53). None when the log could not be written (the answer is still returned).
    turn["query_id"] = log_query("chat", message, elapsed_ms(start), found=found,
                                 answer_mode=turn["answer"]["mode"],
                                 rewritten_query=turn["question"] if turn["question"] != message else None)
    if body.conversation_id:
        turn["saved"] = conversations.save_turn(body.conversation_id, message, turn)
    return turn


class RatingBody(BaseModel):
    query_id: int = Field(ge=1)               # the query_id returned by POST /chat with the answer
    rating: Literal["good", "bad"]


@app.post("/ratings")
def rate_answer(body: RatingBody, user=Depends(auth.current_user)):
    # P7-53 (FR-010): a learner marks a chat answer as a good or a bad response. Rating the same
    # answer again replaces the first rating (one rating per user and answer).
    result = ratings.save_rating(body.query_id, user["id"], body.rating)
    if result == ratings.UNKNOWN_ANSWER:
        raise HTTPException(status_code=404, detail="answer not found")
    if result == ratings.UNKNOWN_USER:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return {"status": "saved", "rating": body.rating}


@app.get("/admin/bad-answers")
def admin_bad_answers(user=Depends(auth.require_admin)):
    # UC-04, FR-010: the answers rated bad that are not handled yet, each with its main figure.
    return {"answers": ratings.bad_answers()}


@app.post("/admin/bad-answers/{query_id}/{user_id}/handled")
def admin_handle_bad_answer(query_id: int, user_id: int, user=Depends(auth.require_admin)):
    if not ratings.mark_handled(query_id, user_id, user["id"]):
        raise HTTPException(status_code=404, detail="answer not found or already handled")
    return {"status": "handled"}


@app.get("/admin/qa")
def admin_qa(status: str = "open", reason: str = "all", handbook: str | None = None,
             user=Depends(auth.require_admin)):
    # UC-04 step 1: the QA queue, one item per figure, filtered by status, reason and handbook.
    try:
        return qa.queue(status, reason, handbook or None)
    except qa.QAError as exc:
        raise HTTPException(status_code=exc.args[1], detail=exc.args[0]) from None


@app.get("/admin/figures/{figure_id}")
def admin_figure(figure_id: int, user=Depends(auth.require_admin)):
    # UC-04 step 2: the figure, its caption, page, paragraphs, the questions that triggered the reports,
    # and its history (who changed what and when).
    found = qa.figure_detail(figure_id)
    if found is None:
        raise HTTPException(status_code=404, detail="figure not found")
    return found


class ReviewBody(BaseModel):
    action: Literal["confirm", "correct", "remove", "restore", "note", "approve_description", "reject_description"]
    caption: str | None = Field(default=None, max_length=1000)
    figure_number: str | None = Field(default=None, max_length=12)
    printed_page: str | None = Field(default=None, max_length=20)
    pdf_page: int | None = Field(default=None, ge=1)
    passage: str | None = Field(default=None, max_length=5000)
    description: str | None = Field(default=None, max_length=6000)
    note: str | None = Field(default=None, max_length=1000)


@app.post("/admin/figures/{figure_id}/review")
def admin_review_figure(figure_id: int, body: ReviewBody, user=Depends(auth.require_admin)):
    # UC-04 steps 4-6 and A1, A2: confirm, correct, remove, restore, or leave a note. Recorded with the
    # admin and the time; a correction is re-embedded so later searches use it (503 if the embedding
    # service fails: nothing is saved then).
    fields = body.model_dump(exclude_none=True, exclude={"action", "note"})
    try:
        return qa.review(figure_id, user["id"], body.action, fields, body.note)
    except qa.QAError as exc:
        raise HTTPException(status_code=exc.args[1], detail=exc.args[0]) from None
    except embedding.EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=f"embedding service unavailable, nothing was saved ({exc})") from None


@app.get("/admin/figures/{figure_id}/{kind}")
def admin_figure_file(figure_id: int, kind: Literal["image", "thumbnail", "page-image"],
                      user=Depends(auth.require_admin)):
    # The images of any figure, removed ones included, for the QA page (Admins only).
    path = qa.file_for(figure_id, kind)
    if path is None:
        raise HTTPException(status_code=404, detail="image not found")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


@app.get("/admin/coverage")
def admin_coverage(user=Depends(auth.require_admin)):
    # FR-006 / UC-08: per handbook and chapter, pages processed, figures extracted, captions bound,
    # figures to review and figures reported by learners. Admins only (403 for a Learner).
    return coverage.summary()


@app.get("/admin/coverage/{handbook_id}/chapters/{chapter}")
def admin_coverage_chapter(handbook_id: str, chapter: str, user=Depends(auth.require_admin)):
    # UC-08 step 4: the figures of one chapter, problem figures first.
    found = coverage.chapter_figures(handbook_id, chapter)
    if found is None:
        raise HTTPException(status_code=404, detail="no figures in this chapter")
    return found


@app.get("/admin/analytics")
def admin_analytics(start: str = Query(..., alias="from"), end: str = Query(..., alias="to"),
                    user=Depends(auth.require_admin)):
    # P7-43 (FR-007, UC-09, FR-010): volume, latency, failure rate, unanswered questions and the
    # bad responses for the days from..to (included, UTC). Admins only (403 for a Learner).
    try:
        period = analytics.check_period(analytics.parse_day(start, "from"), analytics.parse_day(end, "to"))
    except analytics.PeriodError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return analytics.summary(*period)


@app.post("/admin/documents", status_code=202)
def upload_document(file: UploadFile = File(...), id: str = Form(...), title: str = Form(...),
                    source_url: str = Form(...), licence: str = Form(...), retrieved_at: str = Form(""),
                    reingest: bool = Form(False), user=Depends(auth.require_admin)):
    # P7-54 (UC-01, BR-001, BR-003; supervisor 13 Nov): an Admin uploads a handbook PDF from the
    # Sources panel. The file is checked and stored, then the ingestion runs in the background:
    # 202 Accepted with the job id; the page follows the job with GET /admin/ingestion-jobs/{id}.
    # UC-01 A5: a handbook already loaded answers 409 with code "already_loaded"; sending the same
    # form again with reingest=true replaces it (the old data is kept if that job fails).
    try:
        job_id = ingest_jobs.save_upload(file.file, id, title, source_url, licence, retrieved_at, user["id"],
                                         reingest=reingest)
    except ingest_jobs.UploadError as exc:
        return JSONResponse({"detail": exc.args[0], **exc.extra}, status_code=exc.args[1])
    ingest_jobs.start(job_id)
    return {"job_id": job_id, "status": "queued"}


@app.get("/admin/documents")
def admin_documents(user=Depends(auth.require_admin)):
    # The Sources panel (P7-40): every handbook in the database and the recent ingestion jobs.
    return {"documents": ingest_jobs.list_documents(), "jobs": ingest_jobs.list_jobs()}


class ReindexBody(BaseModel):
    handbook_id: str = Field("ALL", min_length=1, max_length=60)   # one handbook id, or "ALL"


@app.post("/admin/reindex", status_code=202)
def admin_reindex(body: ReindexBody, user=Depends(auth.require_admin)):
    # P7-32 (FR-008, UC-10): rebuild the figure vectors of one handbook or of all, in the background.
    # All vectors are computed before anything is written, so a failure keeps the previous index.
    handbook_id = body.handbook_id.strip()
    try:
        job_id = ingest_jobs.create_reindex_job(handbook_id, user["id"])
    except ingest_jobs.UploadError as exc:
        raise HTTPException(status_code=exc.args[1], detail=exc.args[0]) from None
    ingest_jobs.start(job_id, todo=ingest_jobs.reindex_steps(handbook_id))
    return {"job_id": job_id, "status": "queued"}


@app.post("/admin/figures/{figure_id}/reembed")
def admin_reembed_figure(figure_id: int, user=Depends(auth.require_admin)):
    # P7-32 (UC-04): after an admin corrects a figure (QA queue, P7-41), its vectors are recomputed from
    # its stored text, so the next searches use the correction. Synchronous: one figure is quick.
    import reindex   # ingestion/reindex.py (the folder is on sys.path, see backend/retrieval.py)
    try:
        with retrieval.connect(retrieval.connection_string()) as conn:
            done = reindex.reembed_figure(conn, figure_id)
    except embedding.EmbeddingError as exc:     # nothing was written: the old vectors stay
        raise HTTPException(status_code=503, detail=f"embedding service unavailable, try again later ({exc})") from None
    if done == 0:
        raise HTTPException(status_code=404, detail="figure not found")
    return {"status": "re-embedded", "figure_id": figure_id}


@app.get("/admin/ingestion-jobs/{job_id}")
def admin_ingestion_job(job_id: int, user=Depends(auth.require_admin)):
    job = ingest_jobs.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job


@app.get("/figures/{figure_id}/image", dependencies=[Depends(auth.current_user)])
def figure_image(figure_id: str):
    # figure_id is the DATABASE id. The file path comes from the index, never from the URL.
    path = image_path_for(figure_id)
    if path is None:
        raise HTTPException(status_code=404, detail="figure not found")
    return FileResponse(path, media_type="image/png")


@app.get("/figures/{figure_id}/thumbnail", dependencies=[Depends(auth.current_user)])
def figure_thumbnail(figure_id: str):
    # NFR-001: the compressed thumbnail shown first. DATABASE id, path from the index.
    path = thumbnail_path_for(figure_id)
    if path is None:
        raise HTTPException(status_code=404, detail="thumbnail not available")
    return FileResponse(path, media_type="image/webp")


@app.get("/figures/{figure_id}/page-image", dependencies=[Depends(auth.current_user)])
def figure_page_image(figure_id: str):
    # UC-07: the stored image of the handbook page the figure is on. DATABASE id, path from the index.
    path = page_image_path_for(figure_id)
    if path is None:
        raise HTTPException(status_code=404, detail="page image not available")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/")
def page():
    index = DIST / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=503, detail="Frontend not built. Run: cd frontend && npm install && npm run build")
    return FileResponse(index, media_type="text/html")
