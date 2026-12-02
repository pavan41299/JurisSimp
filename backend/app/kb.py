"""Import and look up statutes and old-to-new mappings.

Usage: python -m app.kb <folder containing the two workbooks>
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import openpyxl
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Statute, Transition, make_engine
from .extract import acts, citations

STATUTES_FILE = "indialawacts_new_sections_dropdown_audit.xlsx"
MAPPINGS_FILE = "comparison_pdf_mappings_only.xlsx"
TITLE_THRESHOLD = 0.75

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
PAIRS = {"IPC": "BNS", "CrPC": "BNSS", "IEA": "BSA"}
IPC_BLOCK_REASON = ("The IPC-BNS source table is unreliable: most old section numbers are "
                    "missing and some of the others are shifted to the wrong row.")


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


# Titles cut from the middle of a sentence. In the source workbook these are
# state amendments (CPC 35-A for Uttar Pradesh, CPC 9A for Maharashtra) that
# were scraped as if they were national sections.
_FRAGMENT_TITLE = re.compile(r"^(?:or Schedule of|of the Code of)\b")


def is_amendment_fragment(title: str) -> bool:
    return bool(_FRAGMENT_TITLE.match(title))


def import_all(session: Session, folder: Path) -> list[str]:
    """Load an empty database and return the statute rows that were left out.

    Never overwrites rows a reviewer may have edited. Any other duplicate
    section violates the database's uniqueness rule and stops the import.
    """
    if session.scalar(select(func.count()).select_from(Statute)):
        raise RuntimeError("Statutes are already loaded. Nothing was changed.")

    excluded = []
    for row in _rows(folder / STATUTES_FILE, "All_Acts"):
        title = _clean(row["Bracket Text"])
        if is_amendment_fragment(title):
            excluded.append(f"{ACT_CODES[row['Act']]} {row['Section Number']}: {title[:90]}")
            continue
        session.add(Statute(
            act=ACT_CODES[row["Act"]], act_name=row["Act"],
            section=_section(row["Section Number"]),
            title=_clean(row["Bracket Text"]), text=_clean(row["Clause"]),
            description=_clean(row["Description"]) or None,
            source=f"{STATUTES_FILE} (indialawacts.in, not an official source)"))
    session.flush()
    statutes = {(s.act, s.section): s for s in session.scalars(select(Statute))}

    for row in _rows(folder / MAPPINGS_FILE, "Combined"):
        old_act = row["Pair"].split()[0]
        old_ref = _clean(row["Old Section"])
        subject = _clean(row["Subject"])
        simple = re.fullmatch(r"\d+-?[A-Z]{0,2}", old_ref)
        old = statutes.get((old_act, _section(old_ref))) if simple else None
        score = similarity(subject, old.title) if old else None

        if old_act == "IPC":
            state, reason = "BLOCKED", IPC_BLOCK_REASON
        elif score is not None and score >= TITLE_THRESHOLD:
            state = "TITLE_MATCHED"
            reason = "The titles agree. This is a consistency check, not a legal review."
        else:
            state = "NEEDS_REVIEW"
            if old:
                reason = "The titles do not agree closely enough."
            elif simple:
                reason = "The old section is missing from the statute data."
            else:
                reason = "The old reference is blank, new, or not a single section."

        session.add(Transition(
            old_act=old_act, old_ref=old_ref or None,
            # A blocked row must not link to a section it may be wrong about.
            old_statute_id=old.id if old and state != "BLOCKED" else None,
            new_act=PAIRS[old_act], new_ref=_clean(row["New Section"]), subject=subject,
            summary=_clean(row["Summary"]), state=state, state_reason=reason,
            title_similarity=score))
    session.commit()
    return excluded


def resolve(session: Session, text: str) -> tuple[list[Statute], list[str]]:
    """Return (matched statutes, unresolved citations).

    A section is matched only when the text names exactly one Act. With none
    or several, choosing an Act would be a guess.
    """
    named = acts(text)
    matched: dict[int, Statute] = {}
    unresolved = []
    for citation in sorted(citations(text)):
        kind, section = citation.split(":")
        statute = None
        if kind == "S" and len(named) == 1:
            statute = session.scalar(select(Statute).where(
                Statute.act == next(iter(named)),
                Statute.section == section.split("(")[0]))
        if statute:
            matched[statute.id] = statute
        else:
            unresolved.append(citation)
    return list(matched.values()), unresolved


def public_transitions(session: Session, statute: Statute) -> list[Transition]:
    return list(session.scalars(select(Transition).where(
        Transition.old_statute_id == statute.id, Transition.state == "REVIEWED")))


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    engine = make_engine()
    with Session(engine) as session:
        excluded = import_all(session, Path(sys.argv[1]))
        print("database:", engine.url.render_as_string(hide_password=True))
        print("left out (state amendments, not national sections):", len(excluded))
        for item in excluded:
            print("  ", item)
        print("statutes:", session.scalar(select(func.count()).select_from(Statute)))
        states = Counter((t.old_act, t.state) for t in session.scalars(select(Transition)))
        print("transitions:", sum(states.values()))
        for (act, state), count in sorted(states.items()):
            print(f"  {act:5} {state:14} {count}")


if __name__ == "__main__":
    main()
