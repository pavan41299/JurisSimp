"""HTTP API for a single computer. It is not ready for public hosting."""
# Do not add "from __future__ import annotations" here. FastAPI could not then
# resolve the Db and Owner types, which are defined inside create_app.
import csv
import hashlib
import io
import hmac
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, UploadFile
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .db import Statute, make_engine
from .export import TYPES, export
from .ingest import MAX_BYTES, UnreadableDocument, check_text, read_pdf
from . import glossary
from .kb import NATIONAL, public_transitions, replaced
from .llm import Model, OllamaModel
from .models import Document, Job, Judgment, PdfJudgment, Rating, Story, Unit, now
from .pipeline import fkgl
from .verify import verify
from .worker import Worker, queue_story, story_versions

WEB_FILES = Path(__file__).resolve().parents[2] / "frontend" / "out"
COOKIE = "juris_workspace"
ACTIVE = ("QUEUED", "RUNNING")


class TextIn(BaseModel):
    title: str = Field(default="Pasted text", min_length=1, max_length=300)
    text: str


class JobIn(BaseModel):
    document_id: str


class DecisionIn(BaseModel):
    action: Literal["ACCEPT", "EDIT", "KEEP_ORIGINAL"]
    text: str | None = Field(default=None, max_length=20_000)
    reviewer: str = Field(min_length=2, max_length=120)
    rationale: str = Field(min_length=3, max_length=2_000)


class RatingIn(BaseModel):
    score: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1_000)


class ReviewerRatingIn(RatingIn):
    reviewer: str = Field(min_length=2, max_length=120)


class ReleaseIn(BaseModel):
    reviewer: str = Field(min_length=2, max_length=120)
    # The reviewer must confirm that they compared the whole document.
    confirm_full_review: Literal[True]


def document_json(d: Document) -> dict:
    latest = max(d.jobs, key=lambda j: j.created_at, default=None)
    return {"id": d.id, "title": d.title, "kind": d.kind, "pages": len(d.pages) or None,
            "created_at": d.created_at, "job": job_json(latest) if latest else None}


def job_json(j: Job) -> dict:
    return {"id": j.id, "document_id": j.document_id, "status": j.status,
            "total_units": j.total_units, "finished_units": j.finished_units,
            "error": j.error}


def unit_json(u: Unit, draft: bool) -> dict:
    data = {"ordinal": u.ordinal, "page": u.page, "role": u.role, "source": u.source,
            "final": u.final, "original_kept": u.final == u.source, "grade": u.grade}
    if draft:
        data |= {"disposition": u.disposition, "reasons": u.reasons,
                 "attempts": u.attempts, "decision": u.decision,
                 "decided_by": u.decided_by, "rationale": u.rationale}
    return data


def result_json(j: Job, draft: bool) -> dict:
    return {"job": job_json(j), "title": j.document.title, "reviewer": j.reviewer,
            "released_at": j.released_at, "manifest": j.manifest,
            "original_grade": fkgl(j.document.text),
            "final_grade": fkgl("\n\n".join(u.final for u in j.units)),
            "originals_kept": sum(u.final == u.source for u in j.units),
            "glossary": glossary.find(j.document.text),
            "units": [unit_json(u, draft) for u in j.units]}


def create_app(engine=None, model: Model | None = None, reviewer_token: str | None = None,
               start_worker: bool = True) -> FastAPI:
    engine = engine or make_engine()
    reviewer_token = reviewer_token or os.environ.get("JURIS_REVIEWER_TOKEN", "")
    worker = Worker(engine, model or OllamaModel())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if start_worker:
            worker.start()
        yield
        if start_worker:
            worker.stop()

    app = FastAPI(title="JurisSimplify", version="0.1.0", lifespan=lifespan)
    # Stops other websites from reaching this local service through DNS rebinding.
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def set_cache_rules(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/api/"):
            # Judgment text and drafts must not be left in the browser's cache.
            response.headers["Cache-Control"] = "no-store"
        elif not path.startswith("/_next/static/"):
            # Without this, a browser can keep showing an old page after an
            # update. Files in /_next/static/ get new names when they change.
            response.headers["Cache-Control"] = "no-cache"
        return response

    def db():
        with Session(engine) as session:
            yield session

    def workspace(request: Request, response: Response) -> str:
        """Identify this browser's private workspace. Only a hash is stored."""
        token = request.cookies.get(COOKIE, "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            token = secrets.token_urlsafe(32)
            response.set_cookie(COOKIE, token, httponly=True, samesite="strict",
                                max_age=365 * 24 * 3600)
        return hashlib.sha256(token.encode()).hexdigest()

    def require_reviewer(x_reviewer_token: Annotated[str, Header()] = "") -> None:
        # With no token configured, nobody can act as a reviewer.
        if not reviewer_token or not hmac.compare_digest(
                x_reviewer_token.encode(), reviewer_token.encode()):
            raise HTTPException(403, "A valid reviewer token is required.")

    Db = Annotated[Session, Depends(db)]
    Owner = Annotated[str, Depends(workspace)]
    reviewer_only = [Depends(require_reviewer)]

    def own_document(s: Session, owner: str, document_id: str) -> Document:
        d = s.get(Document, document_id)
        if d is None or d.owner != owner:  # never reveal that someone else's ID exists
            raise HTTPException(404, "Not found.")
        return d

    def own_job(s: Session, owner: str, job_id: str) -> Job:
        j = s.get(Job, job_id)
        if j is None or j.document.owner != owner:
            raise HTTPException(404, "Not found.")
        return j

    def released_job(s: Session, owner: str, job_id: str) -> Job:
        j = own_job(s, owner, job_id)
        if j.status != "RELEASED":
            raise HTTPException(409, "A reviewer has not released this result yet.")
        return j

    def lock_for_review(s: Session, job_id: str) -> Job:
        """Take a write lock so a decision and a release cannot overlap."""
        locked = s.execute(update(Job).where(Job.id == job_id, Job.status == "REVIEW_REQUIRED")
                           .values(status="REVIEW_REQUIRED")).rowcount
        if not locked:
            s.rollback()
            if s.get(Job, job_id) is None:
                raise HTTPException(404, "Not found.")
            raise HTTPException(409, "This result is not open for review.")
        return s.get(Job, job_id, populate_existing=True)

    def save(s: Session, owner: str, title: str, kind: str, text: str,
             pages: list[dict], raw: bytes) -> dict:
        d = Document(owner=owner, title=title[:300], kind=kind, text=text, pages=pages,
                     sha256=hashlib.sha256(raw).hexdigest())
        s.add(d)
        s.commit()
        return document_json(d)

    @app.get("/api/v1/health")
    def health(s: Db):
        return {"status": "ok", "model": worker.model.name,
                "reviewer_enabled": bool(reviewer_token),
                "judgments": s.scalar(select(func.count()).select_from(Judgment)),
                "pdf_judgments": s.scalar(select(func.count()).select_from(PdfJudgment)),
                "statutes": s.scalar(select(func.count()).select_from(Statute))}

    # ---- Documents ----
    @app.post("/api/v1/documents/text", status_code=201)
    def add_text(body: TextIn, s: Db, owner: Owner):
        try:
            text = check_text(body.text)
        except UnreadableDocument as error:
            raise HTTPException(422, str(error)) from error
        return save(s, owner, body.title, "text", text, [], text.encode())

    @app.post("/api/v1/documents/pdf", status_code=201)
    def add_pdf(file: UploadFile, s: Db, owner: Owner):
        data = file.file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "The PDF is larger than 25 MB.")
        try:
            text, pages = read_pdf(data)
        except UnreadableDocument as error:
            raise HTTPException(422, str(error)) from error
        return save(s, owner, file.filename or "Uploaded PDF", "pdf", text, pages, data)

    @app.post("/api/v1/documents/library/{judgment_id}", status_code=201)
    def add_from_library(judgment_id: int, s: Db, owner: Owner):
        j = s.get(Judgment, judgment_id)
        if j is None:
            raise HTTPException(404, "Not found.")
        try:
            text = check_text(j.text)
        except UnreadableDocument as error:
            raise HTTPException(422, str(error)) from error
        return save(s, owner, j.title, "library", text, [], text.encode())

    @app.post("/api/v1/documents/pdf-library/{judgment_id}", status_code=201)
    def add_from_pdf_library(judgment_id: int, s: Db, owner: Owner):
        j = s.get(PdfJudgment, judgment_id)
        if j is None:
            raise HTTPException(404, "Not found.")
        try:
            data = Path(j.path).read_bytes()
        except OSError as error:
            raise HTTPException(404, "This PDF has been moved or cannot be opened.") from error
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "The PDF is larger than 25 MB.")
        try:
            text, pages = read_pdf(data)
        except UnreadableDocument as error:
            raise HTTPException(422, str(error)) from error
        return save(s, owner, j.title, "library", text, pages, data)

    @app.get("/api/v1/documents")
    def list_documents(s: Db, owner: Owner):
        return [document_json(d) for d in s.scalars(
            select(Document).where(Document.owner == owner)
            .order_by(Document.created_at.desc()).limit(100))]

    @app.delete("/api/v1/documents/{document_id}", status_code=204)
    def delete_document(document_id: str, s: Db, owner: Owner):
        s.delete(own_document(s, owner, document_id))
        s.commit()

    # ---- Jobs and released results ----
    @app.post("/api/v1/jobs", status_code=202)
    def create_job(body: JobIn, s: Db, owner: Owner):
        d = own_document(s, owner, body.document_id)
        active = next((j for j in d.jobs if j.status in ACTIVE), None)
        if active:
            return job_json(active)
        j = Job(document_id=d.id)
        s.add(j)
        s.commit()
        worker.wake()
        return job_json(j)

    @app.get("/api/v1/jobs/{job_id}")
    def get_job(job_id: str, s: Db, owner: Owner):
        return job_json(own_job(s, owner, job_id))

    def change_job(s: Session, job_id: str, allowed: tuple, status: str) -> dict:
        changed = s.execute(update(Job).where(Job.id == job_id, Job.status.in_(allowed))
                            .values(status=status, error=None)).rowcount
        s.commit()
        if not changed:
            raise HTTPException(409, "The job's current status does not allow this.")
        worker.wake()
        return job_json(s.get(Job, job_id, populate_existing=True))

    @app.post("/api/v1/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, s: Db, owner: Owner):
        own_job(s, owner, job_id)
        return change_job(s, job_id, ACTIVE, "CANCELLED")

    @app.post("/api/v1/jobs/{job_id}/retry")
    def retry_job(job_id: str, s: Db, owner: Owner):
        own_job(s, owner, job_id)
        return change_job(s, job_id, ("FAILED",), "QUEUED")

    @app.get("/api/v1/jobs/{job_id}/result")
    def get_result(job_id: str, s: Db, owner: Owner):
        return result_json(released_job(s, owner, job_id), draft=False)

    @app.get("/api/v1/jobs/{job_id}/draft")
    def get_draft(job_id: str, s: Db, owner: Owner):
        """Let the owner read an unreviewed draft. It can never be exported."""
        j = own_job(s, owner, job_id)
        if j.status != "REVIEW_REQUIRED":
            raise HTTPException(409, "There is no draft to read. Check the status in My documents.")
        data = result_json(j, draft=False) | {"draft": True}
        # Say why parts were flagged, but leave out AI attempts and reviewer notes.
        for item, u in zip(data["units"], j.units, strict=True):
            item |= {"disposition": u.disposition, "reasons": u.reasons}
        return data

    # ---- SIMPLIFIED version. It is never reviewed or exported. ----
    def story_json(j: Job) -> dict:
        if j.status not in ("REVIEW_REQUIRED", "RELEASED"):
            raise HTTPException(409, "This judgment has not finished processing.")
        st = j.story
        ready = st is not None and st.status == "READY"
        source = {u.ordinal: u.source for u in j.units}
        return {
            "status": st.status if st else "NONE",
            "done": len(st.chapters) if st else 0,
            "total": st.total if st else None,
            "error": st.error if st else None,
            "outdated": ready and st.manifest != story_versions(worker.model),
            # An unfinished story could be mistaken for the whole judgment.
            "chapters": [{
                "title": c["title"], "text": c["text"], "original": c["original"],
                "first": c["first"], "last": c["last"],
                "source": [source[i] for i in range(c["first"], c["last"] + 1)],
            } for c in st.chapters] if ready else [],
            "orders": [{"ordinal": u.ordinal, "page": u.page, "text": u.source}
                       for u in j.units if u.role == "OPERATIVE"] if ready else [],
        }

    @app.get("/api/v1/jobs/{job_id}/story")
    def get_story(job_id: str, s: Db, owner: Owner):
        return story_json(own_job(s, owner, job_id))

    @app.post("/api/v1/jobs/{job_id}/story", status_code=202)
    def create_story(job_id: str, s: Db, owner: Owner):
        """Create it, retry it, or replace one made with older rules."""
        current = story_json(own_job(s, owner, job_id))
        if current["status"] == "NONE":
            queue_story(s, job_id)
        elif current["status"] == "FAILED" or current["outdated"]:
            s.execute(update(Story).where(Story.job_id == job_id,
                                          Story.status == current["status"])
                      .values(status="QUEUED", error=None))
            s.commit()
        worker.wake()
        s.expire_all()
        return story_json(own_job(s, owner, job_id))

    @app.get("/api/v1/jobs/{job_id}/export")
    def export_result(job_id: str, format: Literal["txt", "json", "pdf", "docx"],
                      s: Db, owner: Owner):
        j = released_job(s, owner, job_id)
        return Response(export(j, format), media_type=TYPES[format], headers={
            "Content-Disposition": f'attachment; filename="judgment-{j.id}.{format}"',
            "X-Content-Type-Options": "nosniff"})

    # ---- Review ----
    @app.get("/api/v1/reviews", dependencies=reviewer_only)
    def list_reviews(s: Db):
        return [job_json(j) | {"title": j.document.title} for j in s.scalars(
            select(Job).where(Job.status == "REVIEW_REQUIRED").order_by(Job.created_at))]

    @app.get("/api/v1/reviews/{job_id}", dependencies=reviewer_only)
    def get_review(job_id: str, s: Db):
        j = s.get(Job, job_id)
        if j is None or j.status not in ("REVIEW_REQUIRED", "RELEASED"):
            raise HTTPException(404, "Not found.")
        return result_json(j, draft=True)

    @app.post("/api/v1/reviews/{job_id}/units/{ordinal}", dependencies=reviewer_only)
    def decide(job_id: str, ordinal: int, body: DecisionIn, s: Db):
        j = lock_for_review(s, job_id)
        u = s.scalar(select(Unit).where(Unit.job_id == j.id, Unit.ordinal == ordinal))
        if u is None:
            raise HTTPException(404, "Not found.")
        if body.action == "EDIT":
            text = (body.text or "").strip()
            report = verify(u.source, text)
            if report.verdict == "REJECT":
                # A reviewer cannot override a known critical problem.
                raise HTTPException(422, {
                    "message": "This edit changes important legal details.",
                    "problems": [f"{f.check}: {f.message}" for f in report.findings]})
            u.final = text
            u.reasons = [f"{f.check}: {f.message}" for f in report.findings]
        elif body.action == "KEEP_ORIGINAL":
            u.final = u.source
        u.grade = fkgl(u.final)
        u.decision, u.decided_by, u.rationale = body.action, body.reviewer, body.rationale
        s.commit()
        return unit_json(u, draft=True)

    @app.post("/api/v1/reviews/{job_id}/release", dependencies=reviewer_only)
    def release(job_id: str, body: ReleaseIn, s: Db):
        j = lock_for_review(s, job_id)
        if not j.units or [u.ordinal for u in j.units] != list(range(j.total_units or 0)):
            raise HTTPException(409, "Some parts of the judgment are missing.")
        pending = [u.ordinal for u in j.units
                   if u.disposition == "NEEDS_REVIEW" and not u.decision]
        if pending:
            raise HTTPException(409, f"{len(pending)} part(s) still need a decision.")
        j.status, j.reviewer, j.released_at = "RELEASED", body.reviewer, now()
        s.commit()
        return job_json(j)

    # ---- Library and statutes ----
    @app.get("/api/v1/library")
    def library(s: Db, q: str = "", offset: int = 0,
                source: Literal["text", "pdf"] = "text"):
        table = PdfJudgment if source == "pdf" else Judgment
        number = PdfJudgment.case_no if source == "pdf" else Judgment.case_id
        query = select(table.id, number.label("case_id"), table.title, table.date)
        for word in q.split()[:8]:
            query = query.where(table.title.icontains(word, autoescape=True)
                                | number.icontains(word, autoescape=True)
                                | table.date.icontains(word, autoescape=True))
        rows = s.execute(query.order_by(table.id).offset(max(0, offset)).limit(25))
        return [dict(r._mapping) for r in rows]

    HOW = {"TITLES_MATCH": "From the comparison table. The section titles agree.",
           "FROM_TABLE": "From the comparison table.",
           "NEW_PROVISION": "The comparison table lists this as new, with no older section."}

    def link_json(t, act: str, section: str | None) -> dict:
        return {"act": act, "section": section, "subject": t.subject,
                "summary": t.summary, "how": HOW.get(t.state, t.state_reason)}

    @app.get("/api/v1/statutes")
    def statutes(s: Db, act: str, section: str):
        rows = list(s.scalars(select(Statute).where(
            func.lower(Statute.act) == act.lower(),
            func.replace(func.lower(Statute.section), "-", "")
            == section.strip().lower().replace("-", "").replace(" ", ""))
            .order_by(Statute.jurisdiction != NATIONAL, Statute.jurisdiction)))
        if not rows:
            raise HTTPException(404, "This section is not in the statute data.")
        st = rows[0]
        return {"act": st.act_name, "section": st.section, "title": st.title,
                "text": st.text, "source": st.source, "jurisdiction": st.jurisdiction,
                "new_law": [link_json(t, t.new_act, t.new_ref) for t in public_transitions(s, st)],
                "old_law": [link_json(t, t.old_act, t.old_ref if t.old_statute_id else None)
                            for t in replaced(s, st)],
                "state_versions": [{"jurisdiction": x.jurisdiction, "title": x.title,
                                    "text": x.text, "source": x.source} for x in rows[1:]]}

    @app.get("/api/v1/dictionary")
    def dictionary(q: str = ""):
        return {"version": glossary.version(), "terms": glossary.entries(q[:80])}

    # ---- Ratings. Real ratings from people, kept for research. ----
    def save_rating(s: Session, job: Job, kind: str, rater: str, body: RatingIn) -> dict:
        rating = s.scalar(select(Rating).where(
            Rating.job_id == job.id, Rating.kind == kind, Rating.rater == rater))
        if rating is None:
            rating = Rating(job_id=job.id, kind=kind, rater=rater, score=body.score)
            s.add(rating)
        rating.score, rating.comment, rating.created_at = body.score, body.comment, now()
        s.commit()
        return {"kind": kind, "score": rating.score, "comment": rating.comment}

    @app.get("/api/v1/jobs/{job_id}/rating")
    def my_rating(job_id: str, s: Db, owner: Owner):
        j = own_job(s, owner, job_id)
        r = s.scalar(select(Rating).where(Rating.job_id == j.id, Rating.kind == "UNDERSTANDING",
                                          Rating.rater == owner))
        return {"kind": "UNDERSTANDING", "score": r.score if r else None,
                "comment": r.comment if r else None}

    @app.post("/api/v1/jobs/{job_id}/rating")
    def rate(job_id: str, body: RatingIn, s: Db, owner: Owner):
        j = own_job(s, owner, job_id)
        if j.status not in ("REVIEW_REQUIRED", "RELEASED"):
            raise HTTPException(409, "You can rate it once it has finished processing.")
        return save_rating(s, j, "UNDERSTANDING", owner, body)

    @app.post("/api/v1/reviews/{job_id}/rating", dependencies=reviewer_only)
    def rate_as_reviewer(job_id: str, body: ReviewerRatingIn, s: Db):
        j = s.get(Job, job_id)
        if j is None or j.status not in ("REVIEW_REQUIRED", "RELEASED"):
            raise HTTPException(404, "Not found.")
        return save_rating(s, j, "FAITHFULNESS", body.reviewer, body)

    @app.get("/api/v1/ratings.csv", dependencies=reviewer_only)
    def export_ratings(s: Db):
        """All ratings. Owners are not identified, only numbered per document."""
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["job_id", "title", "model", "kind", "rater", "score", "comment", "rated_at"])
        seen: dict[str, int] = {}
        for r in s.scalars(select(Rating).order_by(Rating.created_at)):
            rater = r.rater
            if r.kind == "UNDERSTANDING":
                rater = f"reader {seen.setdefault(r.rater, len(seen) + 1)}"
            writer.writerow([r.job_id, r.job.document.title, r.job.manifest.get("model", ""),
                             r.kind, rater, r.score, r.comment or "", r.created_at.isoformat()])
        return Response(buffer.getvalue(), media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": 'attachment; filename="jurissimplify-ratings.csv"'})

    # Added last so that it cannot hide the API routes above.
    if WEB_FILES.is_dir():
        app.mount("/", StaticFiles(directory=WEB_FILES, html=True), name="web")
    return app
