"""Split text into source-linked sentences and assign one role to each."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .lexicon import LEXICON_FILE

CUE_FILE = Path(__file__).resolve().parents[1] / "resources" / "cue_words.yaml"
# Priority order from Algorithm 1 in the paper.
PRIORITY = ("OPERATIVE", "DEONTIC", "STATUTORY", "ISSUE", "REASONING", "FACT")

_ABBREVIATIONS = {
    "no", "nos", "v", "vs", "mr", "mrs", "ms", "dr", "sri", "smt", "shri", "hon",
    "rs", "s", "ss", "sec", "secs", "art", "arts", "cl", "para", "paras", "p", "pp",
    "ors", "anr", "ltd", "co", "pvt", "govt", "cr", "crl", "etc", "i.e", "e.g", "viz",
    "u/s", "st", "vol", "ed", "exh", "exhs", "ex", "ext", "exts", "j", "jj", "cj", "r/w",
    "sq", "pw", "dw", "annex",
}
_END = re.compile(r"[.?!][\"'”’)\]]*(?=\s+[\"'“‘(\[]*[A-Z0-9])")
_PARAGRAPH = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Sentence:
    text: str
    start: int  # offset into the text passed to split_sentences
    end: int


@dataclass(frozen=True)
class Role:
    name: str
    secondary: tuple[str, ...]
    needs_review: bool
    reason: str | None
    cue_version: str


def _is_abbreviation(text: str, dot: int) -> bool:
    word = re.search(r"(\S+)$", text[max(0, dot - 20):dot])
    if not word:
        return False
    token = word[1].lstrip("([\"'“‘").lower()
    if token in _ABBREVIATIONS:
        return True
    # Initials such as "K." or "A.V.", and paragraph numbers such as "12."
    # at the start of a line.
    if re.fullmatch(r"(?:[a-z]\.)*[a-z]", token):
        return True
    line = text[text.rfind("\n", 0, dot) + 1:dot]
    return bool(re.fullmatch(r"\s*\d{1,3}", line))


def split_sentences(text: str) -> list[Sentence]:
    breaks = {0, len(text)}
    breaks.update(m.end() for m in _PARAGRAPH.finditer(text))
    for m in _END.finditer(text):
        if text[m.start()] != "." or not _is_abbreviation(text, m.start()):
            breaks.add(m.end())
    points = sorted(breaks)
    sentences = []
    for start, end in zip(points, points[1:]):
        chunk = text[start:end]
        stripped = chunk.strip()
        if stripped:
            begin = start + len(chunk) - len(chunk.lstrip())
            sentences.append(Sentence(stripped, begin, begin + len(stripped)))
    return sentences


@lru_cache(maxsize=1)
def load_cues() -> dict:
    data = yaml.safe_load(CUE_FILE.read_text(encoding="utf-8"))
    if set(data["roles"]) != set(PRIORITY):
        raise ValueError(f"cue_words.yaml must define exactly these roles: {PRIORITY}")

    def compiled(patterns):
        return [re.compile(p, re.I | re.S) for p in patterns]

    return {
        "version": data["version"],
        "status": data["status"],
        "roles": {name: compiled(p) for name, p in data["roles"].items()},
        "historical": compiled(data["historical"]),
        "current": compiled(data["current"]),
    }


@lru_cache(maxsize=1)
def load_lexicon() -> dict:
    """Load the optional research cue list. See app/lexicon.py."""
    if not LEXICON_FILE.exists():
        return {"version": "no-lexicon", "STRONG": {}, "HINT": {}}
    data = json.loads(LEXICON_FILE.read_text(encoding="utf-8"))
    result = {"version": data["version"]}
    for use in ("STRONG", "HINT"):
        result[use] = {}
        for role in PRIORITY:
            phrases = sorted((e["phrase"] for e in data["entries"]
                              if e["use"] == use and e["role"] == role),
                             key=len, reverse=True)
            if phrases:
                body = "|".join(r"\s+".join(map(re.escape, p.split())) for p in phrases)
                result[use][role] = re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.I)
    return result


def cue_version() -> str:
    return f"{load_cues()['version']}+{load_lexicon()['version']}+roles-2"


# A request for an order, or an order that is only possible, is not an order.
_REQUESTED = re.compile(
    r"\b(?:asked|prayed|prays|sought|seeks|requested|urged|submitted|contended|argued)\b"
    r".{0,120}\b(?:be|to be|should be)\s+(?:allowed|dismissed|rejected|quashed|set aside|"
    r"remanded|acquitted|convicted)\b"
    r"|\b(?:would|should|could|might|may)\s+(?:have\s+(?:to\s+be|been)|be)\s+"
    r"(?:allowed|dismissed|rejected|quashed|set aside|remanded)\b", re.I | re.S)
# "We must decide whether..." introduces an issue. It is not a party's duty.
_COURT_TASK = re.compile(
    r"\b(?:court|we)\s+(?:must|shall|has to|have to)\s+"
    r"(?:decide|determine|consider|examine)\s+whether\b", re.I)


def classify(text: str) -> Role:
    cues, lexicon = load_cues(), load_lexicon()

    def matches(patterns) -> bool:
        return any(p.search(text) for p in patterns)

    def suggested(use: str) -> list[str]:
        return [r for r in PRIORITY if r in lexicon[use] and lexicon[use][r].search(text)]

    reason = None

    def guard(roles: list[str]) -> list[str]:
        """Remove roles that the rest of the sentence contradicts."""
        nonlocal reason
        roles = list(roles)
        if "OPERATIVE" in roles and _REQUESTED.search(text) and not matches(cues["current"]):
            roles.remove("OPERATIVE")
            reason = "May describe an order that was requested or only possible."
        if "OPERATIVE" in roles and matches(cues["historical"]):
            if matches(cues["current"]):
                reason = "Mentions both this court's order and an earlier decision."
            else:
                roles.remove("OPERATIVE")
                reason = "May describe another court's order."
        if "DEONTIC" in roles and _COURT_TASK.search(text):
            roles.remove("DEONTIC")
            if "ISSUE" not in roles:
                roles.append("ISSUE")
                roles.sort(key=PRIORITY.index)
        return roles

    found = guard([r for r in PRIORITY if matches(cues["roles"][r])])
    # The research list never overrides a rule. It is used only if none matched.
    if not found:
        found = guard(suggested("STRONG"))
        if found and found[0] in ("OPERATIVE", "DEONTIC"):
            reason = reason or "This role comes only from an unvalidated research cue."
    if not found:
        found = guard(suggested("HINT"))
        if found:
            reason = reason or "This role comes only from a weak, unvalidated research cue."
    if not found:
        found = ["FACT"]
        reason = reason or "No cue matched, so this defaulted to Fact."

    return Role(found[0], tuple(found[1:]), reason is not None, reason, cue_version())
