"""Run queued jobs one at a time, saving progress after every unit.

This uses the database as its queue instead of Celery, which does not
officially support Windows. Run only ONE API process: at startup, the worker
takes over any job left RUNNING, which is only safe with a single worker.
"""
from __future__ import annotations

import logging
import threading

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import extract, llm, nlp, story, summary, verify
from .ingest import page_at
from .llm import Model, ModelUnavailable
from .models import Job, Story, Summary, Unit, now
from .nlp import split_sentences
from .pipeline import simplify_unit

log = logging.getLogger(__name__)


def _set_status(session: Session, job_id: str, before: str, after: str, **values) -> bool:
    """Change the status only if it is still `before`, so a cancellation wins."""
    changed = session.execute(
        update(Job).where(Job.id == job_id, Job.status == before)
        .values(status=after, **values)).rowcount == 1
    session.commit()
    return changed


def run_job(engine, model: Model, job_id: str) -> None:
    with Session(engine) as session:
        if not _set_status(session, job_id, "QUEUED", "RUNNING", error=None):
            return
        try:
            _process(session, model, job_id)
        except ModelUnavailable:
            session.rollback()
            _set_status(session, job_id, "RUNNING", "FAILED",
                        error="The language model is unavailable. Start Ollama, then retry.")
        except Exception as error:
            session.rollback()
            # Log only the error type, because the message could contain judgment text.
            log.error("job %s failed: %s", job_id, type(error).__name__)
            _set_status(session, job_id, "RUNNING", "FAILED",
                        error="Processing failed. Progress was saved, so you can retry.")


def _process(session: Session, model: Model, job_id: str) -> None:
    job = session.get(Job, job_id)
    text, pages = job.document.text, job.document.pages
    sentences = split_sentences(text)
    versions = {"model": model.name, "prompt": llm.PROMPT_VERSION,
                "extract": extract.RULES_VERSION, "verify": verify.RULES_VERSION,
                "cues": nlp.cue_version(),
                "cue_status": nlp.load_cues()["status"],
                "document_sha256": job.document.sha256}
    done = {u.ordinal for u in job.units}
    if done and job.manifest != versions:
        # Never mix units made with different models or rules in one result.
        job.units.clear()
        session.flush()
        done = set()
    job.manifest = versions
    job.total_units, job.finished_units = len(sentences), len(done)
    session.commit()

    for ordinal, sentence in enumerate(sentences):
        if ordinal in done:
            continue
        status = session.scalar(select(Job.status).where(Job.id == job_id))
        session.commit()  # end the transaction before the slow model call
        if status != "RUNNING":
            return
        r = simplify_unit(session, model, sentence.text, ordinal, sentence.start)
        session.commit()
        # Claim the next unit and save it together. If the job was cancelled or
        # deleted during the model call, nothing is saved.
        claimed = session.execute(
            update(Job).where(Job.id == job_id, Job.status == "RUNNING")
            .values(finished_units=Job.finished_units + 1)).rowcount
        if not claimed:
            session.rollback()
            return
        session.add(Unit(
            job_id=job_id, ordinal=ordinal, start=r.start, end=r.end,
            page=page_at(pages, r.start), role=r.role, source=r.source, final=r.final,
            disposition=r.disposition, reasons=r.reasons, attempts=r.attempts,
            grade=r.grade))
        session.commit()

    if _set_status(session, job_id, "RUNNING", "DONE", released_at=now()):
        queue_story(session, job_id)


def story_versions(model: Model) -> dict:
    return {"model": model.name, "prompt": llm.STORY_PROMPT_VERSION,
            "story": story.STORY_VERSION, "extract": extract.RULES_VERSION,
            "verify": verify.RULES_VERSION}


def queue_story(session: Session, job_id: str) -> None:
    """Ask for a SIMPLIFIED version, unless the job already has one."""
    try:
        if session.scalar(select(Story.id).where(Story.job_id == job_id)) is None:
            session.add(Story(job_id=job_id))
            session.commit()
    except IntegrityError:
        # It was added at the same moment, or the document was deleted.
        session.rollback()


def _save_story(session: Session, story_id: int, before: str, **values) -> bool:
    """Save only if the status is still `before`, so a deleted story stays deleted."""
    changed = session.execute(update(Story).where(Story.id == story_id, Story.status == before)
                              .values(**values)).rowcount == 1
    session.commit()
    return changed


def run_story(engine, model: Model, story_id: int) -> None:
    with Session(engine, expire_on_commit=False) as session:
        if not _save_story(session, story_id, "QUEUED", status="RUNNING", error=None):
            return
        try:
            _tell(session, model, story_id)
        except ModelUnavailable:
            session.rollback()
            _save_story(session, story_id, "RUNNING", status="FAILED",
                        error="The language model is unavailable. Start Ollama, then try again.")
        except Exception as error:
            session.rollback()
            log.error("story %s failed: %s", story_id, type(error).__name__)
            _save_story(session, story_id, "RUNNING", status="FAILED",
                        error="The SIMPLIFIED version could not be finished. Finished chapters "
                              "were saved, so you can try again.")


def _tell(session: Session, model: Model, story_id: int) -> None:
    record = session.get(Story, story_id)
    title = record.job.document.title
    units = list(record.job.units)
    groups = story.group_parts(units)
    whole = title + "\n" + "\n".join(u.source for u in units)
    versions = story_versions(model)
    # Never mix chapters made with different models or rules.
    chapters = list(record.chapters) if record.manifest == versions else []
    if not _save_story(session, story_id, "RUNNING", manifest=versions,
                       total=len(groups), chapters=list(chapters)):
        return

    for number, group in enumerate(groups[len(chapters):], len(chapters) + 1):
        # Judgments go first. This story continues from its saved chapters later.
        if session.scalar(select(Job.id).where(Job.status == "QUEUED").limit(1)):
            _save_story(session, story_id, "RUNNING", status="QUEUED")
            return
        session.commit()  # end the transaction before the slow model call
        chapters.append(story.write_chapter(
            model, title, group, whole, f"{number} of {len(groups)}"))
        if not _save_story(session, story_id, "RUNNING", chapters=list(chapters)):
            return
    if _save_story(session, story_id, "RUNNING", status="READY"):
        queue_summary(session, record.job_id)


# ---- Full summary. Written after the SIMPLIFIED version is ready. ----
def summary_versions(model: Model) -> dict:
    return story_versions(model) | {"summary_prompt": llm.SUMMARY_PROMPT_VERSION,
                                    "summary": summary.SUMMARY_VERSION}


def queue_summary(session: Session, job_id: str) -> None:
    try:
        if session.scalar(select(Summary.id).where(Summary.job_id == job_id)) is None:
            session.add(Summary(job_id=job_id))
            session.commit()
    except IntegrityError:
        session.rollback()


def _save_summary(session: Session, summary_id: int, before: str, **values) -> bool:
    changed = session.execute(update(Summary).where(Summary.id == summary_id,
                                                    Summary.status == before)
                              .values(**values)).rowcount == 1
    session.commit()
    return changed


def run_summary(engine, model: Model, summary_id: int) -> None:
    with Session(engine, expire_on_commit=False) as session:
        if not _save_summary(session, summary_id, "QUEUED", status="RUNNING", error=None):
            return
        try:
            job = session.get(Summary, summary_id).job
            if job.story is None or job.story.status != "READY":
                _save_summary(session, summary_id, "RUNNING", status="FAILED",
                              error="The SIMPLIFIED version must be ready first.")
                return
            title, chapters, units = job.document.title, list(job.story.chapters), list(job.units)
            session.commit()  # end the transaction before the slow model calls
            result = summary.write_summary(model, title, chapters, units)
            _save_summary(session, summary_id, "RUNNING", status="READY",
                          paragraphs=result["paragraphs"], problems=result["problems"],
                          manifest=summary_versions(model))
        except ModelUnavailable:
            session.rollback()
            _save_summary(session, summary_id, "RUNNING", status="FAILED",
                          error="The language model is unavailable. Start Ollama, then try again.")
        except Exception as error:
            session.rollback()
            log.error("summary %s failed: %s", summary_id, type(error).__name__)
            _save_summary(session, summary_id, "RUNNING", status="FAILED",
                          error="The full summary could not be written. You can try again.")


class Worker:
    def __init__(self, engine, model: Model):
        self.engine, self.model = engine, model
        self._stop, self._wake = threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._loop, name="worker", daemon=True)

    def start(self) -> None:
        with Session(self.engine) as session:
            session.execute(update(Job).where(Job.status == "RUNNING").values(status="QUEUED"))
            session.execute(update(Story).where(Story.status == "RUNNING").values(status="QUEUED"))
            session.execute(update(Summary).where(Summary.status == "RUNNING")
                            .values(status="QUEUED"))
            session.commit()
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        # A unit cut short here is redone at the next start.
        self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            job_id = story_id = summary_id = None
            try:
                with Session(self.engine) as session:
                    job_id = session.scalar(
                        select(Job.id).where(Job.status == "QUEUED").order_by(Job.created_at))
                    if not job_id:
                        story_id = session.scalar(select(Story.id).where(
                            Story.status == "QUEUED").order_by(Story.created_at))
                    if not job_id and not story_id:
                        summary_id = session.scalar(select(Summary.id).where(
                            Summary.status == "QUEUED").order_by(Summary.created_at))
                if job_id:
                    run_job(self.engine, self.model, job_id)
                elif story_id:
                    run_story(self.engine, self.model, story_id)
                elif summary_id:
                    run_summary(self.engine, self.model, summary_id)
            except Exception as error:
                log.error("worker error: %s", type(error).__name__)
                job_id = story_id = summary_id = None
            if not job_id and not story_id and not summary_id:
                self._wake.wait(timeout=2)
                self._wake.clear()
