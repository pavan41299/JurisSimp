"""Knowledge-base tables.

DATABASE_URL selects PostgreSQL. Without it, a SQLite file is created in
LOCALAPPDATA, outside OneDrive, so the tool can run without Docker.
"""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Statute(Base):
    __tablename__ = "statutes"
    __table_args__ = (UniqueConstraint("act", "section", "jurisdiction"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    act: Mapped[str] = mapped_column(String(20), index=True)
    act_name: Mapped[str] = mapped_column(String(120))
    section: Mapped[str] = mapped_column(String(20))
    # "India" for national law, or the state for a state amendment.
    jurisdiction: Mapped[str] = mapped_column(String(40), default="India")
    title: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(200))
    review_state: Mapped[str] = mapped_column(String(20), default="UNREVIEWED")


class Transition(Base):
    __tablename__ = "transitions"
    id: Mapped[int] = mapped_column(primary_key=True)
    old_act: Mapped[str] = mapped_column(String(20), index=True)
    old_ref: Mapped[str | None] = mapped_column(String(120))
    old_statute_id: Mapped[int | None] = mapped_column(ForeignKey("statutes.id"), index=True)
    new_act: Mapped[str] = mapped_column(String(20))
    new_ref: Mapped[str] = mapped_column(String(120))
    new_statute_id: Mapped[int | None] = mapped_column(ForeignKey("statutes.id"), index=True)
    subject: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    # How the link was made: TITLES_MATCH (the table's subject agrees with a
    # section title), FROM_TABLE (only the comparison table) or NEW_PROVISION
    # (no older section). All links are shown, with this as the explanation.
    state: Mapped[str] = mapped_column(String(20), index=True)
    state_reason: Mapped[str] = mapped_column(Text)
    title_similarity: Mapped[float | None]


def default_url() -> str:
    if url := os.environ.get("DATABASE_URL"):
        return url
    root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "JurisSimplify"
    root.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(root / 'jurissimplify.db').as_posix()}"


def make_engine(url: str | None = None):
    engine = create_engine(url or default_url())
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    return engine
