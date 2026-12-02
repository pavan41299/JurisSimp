"""Convert the research cue workbook into a versioned file the app can use.

Usage: python -m app.lexicon <Indian_Legal_Cue_Words_Research_Lexicon.xlsx>

The workbook says its entries are candidates that have not been validated by
lawyers or tested. This import does not change that.
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import openpyxl

LEXICON_FILE = Path(__file__).resolve().parents[1] / "resources" / "cue_lexicon.json"
STATUS = "RESEARCH_CANDIDATES_NOT_LAWYER_VALIDATED"


def use_for(role: str, strength: str, subtype: str, phrase: str) -> str:
    """Decide how far one entry can be trusted.

    STRONG: can suggest a role when no rule matches.
    HINT:   can suggest a role, but the role always needs review.
    UNUSED: kept for the record, but never used to choose a role.
    """
    # The workbook says conditions cannot make a sentence Deontic on their own,
    # and that citation words such as "act", "order" and "part" are ambiguous.
    if subtype.startswith("Conditional") or subtype == "Citation syntax":
        return "UNUSED"
    if len(phrase.split()) == 1:
        # Words such as "allowed", "may" and "Act" have many ordinary meanings.
        return "HINT" if role in ("FACT", "ISSUE", "REASONING") else "UNUSED"
    return "STRONG" if strength == "High" else "HINT"


def build(workbook: Path) -> dict:
    book = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    try:
        rows = (r for r in book["MASTER CUES"].iter_rows(values_only=True)
                if any(v is not None for v in r))
        header = next(rows)
        entries = []
        for values in rows:
            row = dict(zip(header, values))
            phrase = " ".join(str(row["Cue word / phrase"]).split())
            role = row["Primary role"].upper()
            entries.append({
                "id": row["ID"], "phrase": phrase, "role": role,
                "strength": row["Signal strength"], "subtype": row["Functional subtype"],
                "origin": row["Inventory origin"],
                "use": use_for(role, row["Signal strength"], row["Functional subtype"], phrase)})
    finally:
        book.close()

    # A phrase listed under two roles cannot point to either one reliably.
    roles: dict[str, set] = {}
    for e in entries:
        roles.setdefault(e["phrase"].lower(), set()).add(e["role"])
    for e in entries:
        if len(roles[e["phrase"].lower()]) > 1:
            e["use"] = "UNUSED"

    digest = hashlib.sha256(workbook.read_bytes()).hexdigest()
    return {"version": f"research-{digest[:8]}", "status": STATUS,
            "source": workbook.name, "source_sha256": digest, "entries": entries}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    data = build(Path(sys.argv[1]))
    LEXICON_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("version:", data["version"], "| entries:", len(data["entries"]))
    print("use:", dict(Counter(e["use"] for e in data["entries"])))
    print("strong, by role:", dict(Counter(
        e["role"] for e in data["entries"] if e["use"] == "STRONG")))
