"""Read old-to-new section tables from the indialawacts.in comparison PDFs.

Usage: python -m app.comparison_pdf <folder with IPC_BNS.pdf, CrPC_BNSS.pdf, IEA_BSA.pdf>

Writes backend/resources/law_mappings.csv, which app.kb imports. The older
workbook was made by grouping words by height on the page. Some old section
numbers sit one point higher than their row, so they were lost or put on the
wrong row. This reads the PDF's table structure instead.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[1] / "resources" / "law_mappings.csv"
SOURCE = "https://indialawacts.in/assets/pdf/comparison/COMPARISON%20SUMMARY%20{}%20to%20{}.pdf"
FILES = {"IPC": ("IPC_BNS.pdf", "BNS"), "CrPC": ("CrPC_BNSS.pdf", "BNSS"),
         "IEA": ("IEA_BSA.pdf", "BSA")}
HEADER = re.compile(r"^(bns|bnss|bsa)\b|sections/|^subject$", re.I)


def _clean(cell) -> str:
    return " ".join(str(cell or "").split())


def _columns(row: list[str], old: str) -> list[str]:
    """Return [new section, subject, old section, summary] from any table layout."""
    cells = [c for c in row if c]
    if len(row) == 4:
        cells = row
    elif len(cells) < 4 and len(row) > 4:
        # The first page has empty spacer columns. Keep the four real ones.
        cells = [row[0], *[c for c in row[1:] if c]][:4] + [""] * 4
    cells = (list(cells) + [""] * 4)[:4]
    if old == "IEA":  # this table puts the old section before the subject
        new, old_ref, subject, summary = cells
    else:
        new, subject, old_ref, summary = cells
    return [new, subject, old_ref, summary]


def read_table(path: Path, old: str) -> list[dict]:
    rows: list[dict] = []
    document = pymupdf.open(path)
    for number, page in enumerate(document, 1):
        for table in page.find_tables().tables:
            for raw in table.extract():
                row = [_clean(c) for c in raw]
                if not any(row) or HEADER.search(row[0]) or row[0].lower().startswith("ons"):
                    continue
                new, subject, old_ref, summary = _columns(row, old)
                if not new and rows:
                    # A row that continues from the previous page.
                    last = rows[-1]
                    last["subject"] = f"{last['subject']} {subject}".strip()
                    last["old_ref"] = f"{last['old_ref']} {old_ref}".strip()
                    last["summary"] = f"{last['summary']} {summary}".strip()
                    continue
                rows.append({"new_ref": new, "subject": subject, "old_ref": old_ref,
                             "summary": summary, "page": number})
    return rows


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    folder = Path(sys.argv[1])
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, ["old_act", "old_ref", "new_act", "new_ref", "subject",
                                    "summary", "page", "source"])
        writer.writeheader()
        for old, (name, new) in FILES.items():
            rows = read_table(folder / name, old)
            for r in rows:
                writer.writerow({"old_act": old, "new_act": new, **r,
                                 "source": SOURCE.format(old, new)})
            print(f"{old} to {new}: {len(rows)} rows")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
