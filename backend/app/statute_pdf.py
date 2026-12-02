"""Copy sections that the mapping tables mention, but the statute workbook lacks.

Usage: python -m app.statute_pdf <folder of Act PDFs> <folder with the statute workbook>

Writes backend/resources/extra_statutes.csv, which app.kb imports. The text
comes from the Act PDFs in LAW\\Implementation\\Law,Acts,Sections.
Needs PyMuPDF (AGPL licence) only to rebuild that file. The app does not use it.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import pymupdf
import re

from .kb import MAPPINGS_FILE, STATUTES_FILE, _rows, _section, old_sections, ACT_CODES

OUT = Path(__file__).resolve().parents[1] / "resources" / "extra_statutes.csv"
PDFS = {"IPC": "1 IPC.pdf", "BNS": "2 BNS.pdf", "CrPC": "3 crpc.pdf", "BNSS": "4 BNSS.pdf",
        "IEA": "5 Indian Evidence Act.pdf", "BSA": "6 BSA.pdf"}
# Footnote marks such as "1[" can come before the number.
_START = r"(?m)^\s*(?:\d+\[)?{}\.\s*\[?(?=[A-Z])"
_ANY = re.compile(r"(?m)^\s*(?:\d+\[)?\d{1,3}[A-Z]{0,2}\.\s*\[?(?=[A-Z])")


def needed(workbooks: Path) -> list[tuple[str, str]]:
    have = {(ACT_CODES[r["Act"]], _section(r["Section Number"]))
            for r in _rows(workbooks / STATUTES_FILE, "All_Acts")}
    want = []
    with MAPPINGS_FILE.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            want += [(r["old_act"], s) for s in old_sections(r["old_ref"])]
            new = re.match(r"\d{1,3}[A-Z]{0,2}", r["new_ref"].replace(" ", ""))
            if new:
                want.append((r["new_act"], new[0]))
    return sorted(set(want) - have)


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    pdfs, workbooks = Path(sys.argv[1]), Path(sys.argv[2])
    missing = needed(workbooks)
    texts = {}
    rows = []
    for act, section in missing:
        if act not in PDFS:
            continue
        if act not in texts:
            document = pymupdf.open(pdfs / PDFS[act])
            texts[act] = "\n".join(p.get_text() for p in document).replace("\xa0", " ")
        text = texts[act]
        starts = list(re.finditer(_START.format(re.escape(section)), text))
        if not starts:
            print("not found:", act, section)
            continue
        start = starts[-1]  # the last one is the section itself, after the contents list
        after = _ANY.search(text, start.end())
        body = " ".join(text[start.start(): after.start() if after else start.end() + 3000].split())
        body = body[:4000]
        title = re.sub(r"^\S+\s*", "", body).split(".—")[0].split("—")[0].strip(" .[")[:200]
        rows.append({"act": act, "section": section, "title": title, "text": body,
                     "source": f"{PDFS[act]} (Act PDF in LAW\\Implementation\\Law,Acts,Sections)"})
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, ["act", "section", "title", "text", "source"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"missing {len(missing)}, written {len(rows)} to {OUT}")


if __name__ == "__main__":
    main()
