"""Make a folder of judgment PDFs searchable without copying the files.

Usage: python -m app.pdf_library <judgments.csv> <folder of PDFs>
"""
from __future__ import annotations

import csv
import os
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import make_engine
from .ingest import MAX_BYTES
from .models import PdfJudgment


def expected_name(row: dict) -> str:
    """Return the file name that this CSV row should have."""
    return f"{row['diary_no']}___{row['temp_link'].replace('/', '__')}"


def index_pdfs(session: Session, csv_path: Path, folder: Path) -> Counter:
    """Index PDFs that match a CSV row exactly, and count why others were left out.

    Identical copies are kept, because one judgment can decide several cases
    and each case must still be searchable.
    """
    if session.scalar(select(func.count()).select_from(PdfJudgment)):
        raise RuntimeError("The PDFs are already indexed. Nothing was changed.")
    folder = folder.resolve()
    sizes = {e.name: e.stat().st_size for e in os.scandir(folder) if e.is_file()}
    counts: Counter = Counter()
    seen = set()
    # A wrong character in a name is better than stopping at a damaged row.
    with csv_path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
        for row in csv.DictReader(f):
            name = expected_name(row)
            if name not in sizes:
                counts["CSV row without a matching file"] += 1
            elif name in seen:
                counts["repeated CSV row"] += 1
            else:
                seen.add(name)
                if sizes[name] == 0:
                    counts["empty file"] += 1
                elif sizes[name] > MAX_BYTES:
                    counts["file too large"] += 1
                elif row["language"].strip():
                    counts["marked as another language"] += 1
                else:
                    counts["indexed"] += 1
                    title = " v. ".join(p for p in (
                        " ".join(row["pet"].split()), " ".join(row["res"].split())) if p)
                    session.add(PdfJudgment(
                        path=str(folder / name), title=title or name,
                        case_no=row["case_no"].strip(), date=row["judgment_dates"].strip()))
    counts["file without a CSV row"] = len(sizes) - len(seen)
    session.commit()
    return counts


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    with Session(make_engine()) as db:
        for reason, count in index_pdfs(db, Path(sys.argv[1]), Path(sys.argv[2])).most_common():
            print(f"{count:>7}  {reason}")
