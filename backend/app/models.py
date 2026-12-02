"""Documents, jobs, results and the judgment library."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, backref, mapped_column, relationship

from .db import Base


def new_id() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class Judgment(Base):
    __tablename__ = "judgments"
    # Some case IDs in the corpus repeat, so they cannot be the primary key.
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(Text)
    date: Mapped[str] = mapped_column(String(40), default="")
    text: Mapped[str] = mapped_column(Text)


class PdfJudgment(Base):
    """A judgment PDF that stays in its own folder and is read when needed."""
    __tablename__ = "pdf_judgments"
    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(String(500), unique=True)
    title: Mapped[str] = mapped_column(Text)
    case_no: Mapped[str] = mapped_column(Text, default="")
    date: Mapped[str] = mapped_column(String(40), default="")


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner: Mapped[str] = mapped_column(String(64), index=True)  # hash of the workspace cookie
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(10))  # pdf, text or library
    sha256: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    pages: Mapped[list] = mapped_column(JSON, default=list)  # [{page, start, end}]
    created_at: Mapped[datetime] = mapped_column(default=now)
    jobs: Mapped[list[Job]] = relationship(
        back_populates="document", cascade="all, delete-orphan")


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    # QUEUED, RUNNING, DONE, FAILED or CANCELLED
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    total_units: Mapped[int | None]
    finished_units: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    # Only set on results released by a reviewer before review was removed.
    reviewer: Mapped[str | None] = mapped_column(String(120))
    # When processing finished.
    released_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    document: Mapped[Document] = relationship(back_populates="jobs")
    units: Mapped[list[Unit]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="Unit.ordinal")


class Unit(Base):
    __tablename__ = "units"
    __table_args__ = (UniqueConstraint("job_id", "ordinal"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int]
    start: Mapped[int]
    end: Mapped[int]
    page: Mapped[int | None]
    role: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(Text)
    final: Mapped[str] = mapped_column(Text)
    disposition: Mapped[str] = mapped_column(String(20))
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    attempts: Mapped[list] = mapped_column(JSON, default=list)
    grade: Mapped[float | None]
    # ACCEPT, EDIT or KEEP_ORIGINAL, set only by a reviewer
    decision: Mapped[str | None] = mapped_column(String(20))
    decided_by: Mapped[str | None] = mapped_column(String(120))
    rationale: Mapped[str | None] = mapped_column(Text)
    job: Mapped[Job] = relationship(back_populates="units")


class Rating(Base):
    """A person's 1 to 5 rating of a result.

    UNDERSTANDING comes from the document's owner (how easy it was to follow).
    FAITHFULNESS comes from a reviewer (how well it kept the legal meaning).
    """
    __tablename__ = "ratings"
    __table_args__ = (UniqueConstraint("job_id", "kind", "rater"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    score: Mapped[int]
    # The owner's workspace hash, or the reviewer's typed name.
    rater: Mapped[str] = mapped_column(String(120))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)
    job: Mapped[Job] = relationship(
        backref=backref("ratings", cascade="all, delete-orphan"))


class Story(Base):
    """The SIMPLIFIED version of one job. See app/story.py."""
    __tablename__ = "stories"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True)
    # QUEUED, RUNNING, READY or FAILED
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    total: Mapped[int | None]
    chapters: Mapped[list] = mapped_column(JSON, default=list)
    manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)
    job: Mapped[Job] = relationship(
        backref=backref("story", cascade="all, delete-orphan", uselist=False))


class Summary(Base):
    """The full summary of one job: the whole judgment in one block. See app/summary.py."""
    __tablename__ = "summaries"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True)
    # QUEUED, RUNNING, READY or FAILED
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    paragraphs: Mapped[list] = mapped_column(JSON, default=list)
    # Problems the checks still found after every attempt. Shown as a note.
    problems: Mapped[list] = mapped_column(JSON, default=list)
    manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)
    job: Mapped[Job] = relationship(
        backref=backref("summary", cascade="all, delete-orphan", uselist=False))
