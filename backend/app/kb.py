"""Import and look up statutes and old-to-new mappings.

Usage: python -m app.kb <folder containing the statute workbook> [--rebuild]

--rebuild replaces only the statute and mapping tables. Documents, jobs and
results are not touched.
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import openpyxl
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .db import Base, Statute, Transition, make_engine
from .extract import acts, citations

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
STATUTES_FILE = "indialawacts_new_sections_dropdown_audit.xlsx"
# Rebuilt from the comparison PDFs by app.comparison_pdf.
MAPPINGS_FILE = RESOURCES / "law_mappings.csv"
# Sections the workbook lacks, copied from the Act PDFs by app.statute_pdf.
EXTRA_STATUTES_FILE = RESOURCES / "extra_statutes.csv"
TITLE_THRESHOLD = 0.6
NATIONAL = "India"

ACT_CODES = {
    "Indian Penal Code (IPC) 1860": "IPC",
    "Bharatiya Nyaya Sanhita (BNS) 2023": "BNS",
    "Code of Criminal Procedure (CrPC) 1973": "CrPC",
    "Bharatiya Nagarik Suraksha Sanhita (BNSS) 2023": "BNSS",
    "Indian Evidence Act 1872": "IEA",
    "Bharatiya Sakshya Adhiniyam (BSA) 2023": "BSA",
    "Code of Civil Procedure (CPC) 1908": "CPC",
    "Negotiable Instruments Act, 1881": "NI",
    "Indian Divorce Act, 1869": "IDA",
    "Hindu Marriage Act, 1955": "HMA",
    "Companies Act, 2013": "COMPANIES",
    "Right to Information Act, 2005": "RTI",
    "Motor Vehicles Act, 1988": "MVA",
    "Wildlife (Protection) Act, 1972": "WILDLIFE",
    "Environment (Protection) Act, 1986": "EPA",
    "Biological Diversity Act, 2002": "BDA",
    "Forest (Conservation) Act, 1980": "FCA",
}
ACT_NAMES = {code: name for name, code in ACT_CODES.items()}

# These rows are state amendments, scraped as if they were national sections.
# Their titles are cut from the middle of the amending text.
STATE_AMENDMENTS = {
    ("CPC", "9A"): ("Maharashtra",
                    "Objection to jurisdiction to be decided as a preliminary issue "
                    "(Maharashtra amendment)"),
    ("CPC", "35-A"): ("Uttar Pradesh",
                      "Compensatory costs in respect of false or vexatious claims or "
                      "defences (Uttar Pradesh amendment)"),
}
_FRAGMENT_TITLE = re.compile(r"^(?:or Schedule of|of the Code of)\b")


def _rows(path: Path, sheet: str) -> list[dict]:
    # Limit the columns because formatting can extend a sheet's apparent width.
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = (r for r in workbook[sheet].iter_rows(values_only=True, max_col=7)
                if any(v is not None for v in r))
        header = next(rows)
        return [dict(zip(header, r)) for r in rows]
    finally:
        workbook.close()


def _clean(value) -> str:
    text = str(value or "").strip()
    return "" if text == "None" else re.sub(r"^[:\s]+", "", text)


def _section(value) -> str:
    return re.sub(r"[\s.-]", "", str(value or ""))


def similarity(a: str, b: str) -> float:
    def norm(s: str) -> str:
        return re.sub(r"[^a-z ]", "", s.lower()).strip()
    return SequenceMatcher(None, norm(a), norm(b), autojunk=False).ratio()


def is_amendment_fragment(title: str) -> bool:
    return bool(_FRAGMENT_TITLE.match(title))


def old_sections(ref: str) -> list[str]:
    """Return the base sections in a reference such as "376(1) & 376(2)".

    Clause and paragraph numbers, as in "23 Clause-1" or "3, para 1", are not
    sections. "171-I" is section 171I, and "246 to 249" includes 247 and 248.
    """
    ref = ref or ""
    if len(ref) > 60 or ref.strip().lower() in ("", "new", "-", "—", "–"):
        return []  # a note or a new provision, not a list of sections
    ref = re.sub(r"(?i)\b(?:clause|para)\s*-?\s*\d+", " ", ref)
    ref = re.sub(r"(\d)\s*-\s*([A-Z]{1,2})\b", r"\1\2", ref)
    ref = re.sub(r"\([^)]*\)", " ", ref)
    found = []
    for a, b in re.findall(r"\b(\d{1,3})\s+to\s+(\d{1,3})\b", ref):
        if 0 < int(b) - int(a) < 20:
            found += [str(n) for n in range(int(a), int(b) + 1)]
    found += re.findall(r"\b\d{1,3}[A-Z]{0,2}\b", ref)
    return list(dict.fromkeys(found))


def _base(ref: str) -> str | None:
    m = re.match(r"\d{1,3}[A-Z]{0,2}", ref.replace(" ", ""))
    return m[0] if m else None


def _tidy_ref(ref: str) -> str:
    return re.sub(r"\s+(?=[()/])|(?<=[(/])\s+", "", " ".join(ref.split()))


def import_all(session: Session, folder: Path) -> Counter:
    """Load empty statute and mapping tables, and return counts of what was added."""
    if session.scalar(select(func.count()).select_from(Statute)):
        raise RuntimeError("Statutes are already loaded. Use --rebuild to replace them.")
    counts: Counter = Counter()
    unofficial = f"{STATUTES_FILE} (indialawacts.in, not an official source)"
    for row in _rows(folder / STATUTES_FILE, "All_Acts"):
        act, raw = ACT_CODES[row["Act"]], str(row["Section Number"]).strip()
        title, jurisdiction = _clean(row["Bracket Text"]), NATIONAL
        if (act, raw) in STATE_AMENDMENTS:
            jurisdiction, title = STATE_AMENDMENTS[(act, raw)]
            counts["state amendments"] += 1
        elif is_amendment_fragment(title):
            raise RuntimeError(f"Unexpected state amendment: {act} {raw}. Add it to STATE_AMENDMENTS.")
        session.add(Statute(
            act=act, act_name=row["Act"], section=_section(raw), jurisdiction=jurisdiction,
            title=title, text=_clean(row["Clause"]),
            description=_clean(row["Description"]) or None, source=unofficial))
        counts["statutes from the workbook"] += 1
    with EXTRA_STATUTES_FILE.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            session.add(Statute(act=row["act"], act_name=ACT_NAMES[row["act"]],
                                section=row["section"], jurisdiction=NATIONAL,
                                title=row["title"], text=row["text"], source=row["source"]))
            counts["statutes from the Act PDFs"] += 1
    session.flush()
    statutes = {(s.act, s.section): s for s in session.scalars(
        select(Statute).where(Statute.jurisdiction == NATIONAL))}

    with MAPPINGS_FILE.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            subject = row["subject"].strip()
            if subject.lower() == "subject" or row["old_ref"].lower().endswith("sections"):
                counts["table headings skipped"] += 1
                continue
            new_ref = _tidy_ref(row["new_ref"])
            new = statutes.get((row["new_act"], _base(new_ref) or ""))
            olds = old_sections(row["old_ref"]) or [None]
            for section in olds:
                old = statutes.get((row["old_act"], section)) if section else None
                score = max([similarity(subject, s.title) for s in (old, new) if s], default=None)
                if section is None:
                    state = "NEW_PROVISION"
                elif score is not None and score >= TITLE_THRESHOLD:
                    state = "TITLES_MATCH"
                else:
                    state = "FROM_TABLE"
                session.add(Transition(
                    old_act=row["old_act"], old_ref=section or row["old_ref"] or None,
                    old_statute_id=old.id if old else None, new_act=row["new_act"],
                    new_ref=new_ref, new_statute_id=new.id if new else None, subject=subject,
                    summary=row["summary"], state=state, title_similarity=score,
                    state_reason=f"Comparison table, page {row['page']}: {row['source']}"))
                counts[f"mappings {row['old_act']} {state}"] += 1
    session.commit()
    return counts


def rebuild(engine, folder: Path) -> Counter:
    """Replace the statute and mapping tables. Other tables are not touched."""
    tables = [Transition.__table__, Statute.__table__]
    Base.metadata.drop_all(engine, tables=tables)
    Base.metadata.create_all(engine, tables=tables[::-1])
    with Session(engine) as session:
        return import_all(session, folder)


def resolve(session: Session, text: str) -> tuple[list[Statute], list[str]]:
    """Return (matched statutes, unresolved citations).

    A section is matched only when the text names exactly one Act. With none
    or several, choosing an Act would be a guess. State amendments are not
    matched, because a judgment's state is not known.
    """
    named = acts(text)
    matched: dict[int, Statute] = {}
    unresolved = []
    for citation in sorted(citations(text)):
        kind, section = citation.split(":", 1)
        statute = None
        if kind == "S" and len(named) == 1:
            statute = session.scalar(select(Statute).where(
                Statute.act == next(iter(named)), Statute.jurisdiction == NATIONAL,
                Statute.section == section.split("(")[0]))
        if statute:
            matched[statute.id] = statute
        else:
            unresolved.append(citation)
    return list(matched.values()), unresolved


def public_transitions(session: Session, statute: Statute) -> list[Transition]:
    """Links from an old section to the new law."""
    return list(session.scalars(select(Transition).where(
        Transition.old_statute_id == statute.id).order_by(Transition.id)))


def replaced(session: Session, statute: Statute) -> list[Transition]:
    """Links from older law to a new section."""
    return list(session.scalars(select(Transition).where(
        Transition.new_statute_id == statute.id,
        or_(Transition.old_statute_id.is_not(None), Transition.state == "NEW_PROVISION"))
        .order_by(Transition.id)))


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--rebuild"]
    if len(args) != 1:
        raise SystemExit(__doc__)
    engine = make_engine()
    if "--rebuild" in sys.argv:
        counts = rebuild(engine, Path(args[0]))
    else:
        with Session(engine) as session:
            counts = import_all(session, Path(args[0]))
    print("database:", engine.url.render_as_string(hide_password=True))
    for name, count in sorted(counts.items()):
        print(f"  {name:40} {count}")


if __name__ == "__main__":
    main()
