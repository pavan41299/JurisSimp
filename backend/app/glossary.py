"""Find legal words in text and give their plain meanings."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

DICTIONARY_FILE = Path(__file__).resolve().parents[1] / "resources" / "legal_dictionary.yaml"


@lru_cache(maxsize=1)
def load() -> tuple[str, list[dict], list[tuple[re.Pattern, dict]]]:
    data = yaml.safe_load(DICTIONARY_FILE.read_text(encoding="utf-8"))
    entries = sorted(data["terms"], key=lambda e: e["term"].lower())
    patterns = []
    for entry in entries:
        for form in [entry["term"], *entry.get("also", [])]:
            words = r"[\s-]+".join(map(re.escape, re.split(r"[\s-]+", form)))
            # Short forms in capitals, such as FIR, must match case exactly.
            flags = 0 if form.isupper() else re.I
            patterns.append((re.compile(rf"(?<![\w'])(?:{words})(?![\w'])", flags), entry))
    # Longer forms first, so "anticipatory bail" is found before "bail".
    patterns.sort(key=lambda p: -len(p[0].pattern))
    return data["version"], entries, patterns


def version() -> str:
    return load()[0]


def entries(query: str = "") -> list[dict]:
    q = query.strip().lower()
    return [{"term": e["term"], "meaning": e["meaning"]} for e in load()[1]
            if not q or q in e["term"].lower() or q in e["meaning"].lower()
            or any(q in a.lower() for a in e.get("also", []))]


def find(text: str, limit: int | None = None) -> list[dict]:
    """Return the dictionary entries for words in the text, in reading order."""
    found: dict[str, tuple[int, dict]] = {}
    taken: list[tuple[int, int]] = []
    for pattern, entry in load()[2]:
        for m in pattern.finditer(text):
            # Skip a short form inside a longer one that was already found.
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            if entry["term"] not in found or m.start() < found[entry["term"]][0]:
                found[entry["term"]] = (m.start(), entry)
    ordered = [e for _, e in sorted(found.values(), key=lambda x: x[0])]
    return [{"term": e["term"], "meaning": e["meaning"]} for e in ordered[:limit]]
