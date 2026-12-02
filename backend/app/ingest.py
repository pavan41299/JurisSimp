"""Read PDFs and load the judgment library.

Usage: python -m app.ingest <path to data12.json>
"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import make_engine
from .models import Judgment

MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 100
MAX_CHARS = 500_000
MIN_PAGE_CHARS = 20


class UnreadableDocument(ValueError):
    """The document cannot be processed. The message is safe to show users."""


# Added by the JUDIS website to the top of each page. On later pages it would
# otherwise appear in the middle of a sentence.
_JUDIS_HEADER = re.compile(
    r"\A\s*http://JUDIS\.NIC\.IN\s+SUPREME COURT OF INDIA\s+Page\s+\d+\s+of\s+\d+\s*", re.I)


def unwrap_pdf(data: bytes) -> bytes:
    """Remove the 4-byte length that most JUDIS files have before the PDF.

    Nothing is removed unless that number matches the file's length exactly.
    """
    if data[4:9] == b"%PDF-" and int.from_bytes(data[:4], "little") == len(data) - 4:
        return data[4:]
    return data


def read_pdf(data: bytes) -> tuple[str, list[dict]]:
    """Return the text and each page's position in it.

    Rejects the whole file if any page has little or no text, because leaving
    out a page could hide part of the court's order.
    """
    data = unwrap_pdf(data)
    if not data.startswith(b"%PDF-"):
        raise UnreadableDocument("This file is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UnreadableDocument("Password-protected PDFs are not supported.")
        if len(reader.pages) > MAX_PAGES:
            raise UnreadableDocument(f"The PDF has more than {MAX_PAGES} pages.")
        texts = [_JUDIS_HEADER.sub("", page.extract_text() or "").strip()
                 for page in reader.pages]
    except UnreadableDocument:
        raise
    except Exception as error:  # pypdf raises many types of error for damaged files
        raise UnreadableDocument("This PDF is damaged or cannot be read.") from error

    empty = [i for i, t in enumerate(texts, 1) if len(t) < MIN_PAGE_CHARS]
    if empty or not texts:
        raise UnreadableDocument(
            f"No readable text on page(s) {empty}. They may be blank or scanned. "
            "Scanned pages are not supported yet, and no page can be skipped.")

    text, pages = "", []
    for number, page_text in enumerate(texts, 1):
        if text:
            # A single line break lets a sentence continue onto the next page.
            text += "\n"
        start = len(text)
        text += page_text
        pages.append({"page": number, "start": start, "end": len(text)})
    return check_text(text), pages


def check_text(text: str) -> str:
    if not text.strip():
        raise UnreadableDocument("There is no text to simplify.")
    if len(text) > MAX_CHARS:
        raise UnreadableDocument(f"The text is longer than {MAX_CHARS:,} characters.")
    if "\x00" in text:
        raise UnreadableDocument("The text contains invalid characters.")
    # The safety checks only understand English.
    letters = [c for c in text if c.isalpha()]
    if letters and sum(c.isascii() for c in letters) < 0.8 * len(letters):
        raise UnreadableDocument("Only English judgments are supported for now.")
    return text


def page_at(pages: list[dict], position: int) -> int | None:
    return next((p["page"] for p in pages if p["start"] <= position < p["end"]), None)


def import_judgments(session: Session, path: Path) -> int:
    if session.scalar(select(func.count()).select_from(Judgment)):
        raise RuntimeError("Judgments are already loaded. Nothing was changed.")
    rows = json.loads(path.read_text(encoding="utf-8"))
    for start in range(0, len(rows), 500):
        session.add_all(Judgment(
            case_id=r["case_id"], title=r["title"], date=r["date_of_judgement"] or "",
            # A blank line keeps the corpus's own sentence breaks.
            text="\n\n".join(s.strip() for s in r["judgement_sent"] if s.strip()),
        ) for r in rows[start:start + 500])
        session.flush()
        session.expunge_all()
    session.commit()
    return len(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    with Session(make_engine()) as db:
        print("judgments loaded:", import_judgments(db, Path(sys.argv[1])))
