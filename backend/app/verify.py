"""Compare a rewrite with its source.

PASS means no known problem was detected. It does not mean the rewrite is
legally equivalent, and it never replaces human review before publication.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .extract import extract

RULES_VERSION = "verify-3"

CRITICAL, REVIEW = "critical", "review"


@dataclass(frozen=True)
class Finding:
    check: str
    severity: str
    message: str


@dataclass(frozen=True)
class Report:
    verdict: str  # PASS, REVIEW or REJECT
    findings: tuple[Finding, ...]

    def as_dict(self) -> dict:
        return {"verdict": self.verdict, "rules_version": RULES_VERSION,
                "findings": [asdict(f) for f in self.findings]}


_CONDITION = re.compile(
    r"\b(?:if|unless|until|except|provided\s+that|subject\s+to|failing\s+which|"
    r"on\s+condition|as\s+long\s+as|in\s+default)\b", re.I)
_STRICT = re.compile(
    r"\bonly\s+(?:if|when|after)\b|\bunless\b|\bsubject\s+to\b|\bprovided\s+that\b"
    r"|\bon\s+condition\b", re.I)
_ONLY_IF = re.compile(r"\bonly\s+(?:if|when|after)\b", re.I)
_ASSERTED = re.compile(
    r"\b(?:alleged|submitted|contended|argued|urged|claimed|asserted)\b|\baccording\s+to\b", re.I)
_ATTRIBUTED = re.compile(
    r"\b(?:alleg|submit|contend|argu|urg|assert)\w*\b|\bclaim(?:s|ed)\b"
    r"|\b(?:said|says|stated|states)\b|\baccording\s+to\b", re.I)
_COURT_SPEAKS = re.compile(
    r"\b(?:court|judges?)\s+(?:has\s+|have\s+|also\s+)?(?:says?|said|states?|stated|finds?|found|"
    r"holds?|held|decides?|decided|rules?|ruled|believes?|believed|thinks?|thought|"
    r"notes?|noted|observes?|observed)\b", re.I)
_COURT_IN_SOURCE = re.compile(
    r"\b(?:courts?|judges?|tribunal|magistrate|bench|we|our|us|I|my)\b", re.I)
_NEGATION = re.compile(r"\b(?:not|never|no|nor|neither|without|cannot)\b|n['’]t\b", re.I)
_RELIEF = ("compensation", "damages", "bail", "relief", "costs", "refund", "interest",
           "imprisonment", "fine", "penalty", "injunction", "won", "lost")
_META = re.compile(
    r"\bsystem\s+(?:prompt|instructions?)\b|\bas\s+an\s+ai\b|</?think>"
    r"|\bhere(?:'s|\s+is|\s+are)\s+(?:the|a|your)\s+(?:simplified|rewritten|rewrite|system)\b", re.I)


def _has(word: str, text: str) -> bool:
    return bool(re.search(rf"\b{word}\b", text, re.I))


def _base(citation: str) -> str:
    return citation.split("(")[0]


def verify(source: str, candidate: str) -> Report:
    if not candidate.strip():
        return Report("REJECT", (Finding("COVERAGE", CRITICAL, "The rewrite is empty."),))

    findings: list[Finding] = []

    def add(check: str, severity: str, message: str) -> None:
        findings.append(Finding(check, severity, message))

    src, out = extract(source), extract(candidate)

    if _META.search(candidate) and not (
            _META.search(source) and candidate.strip() == source.strip()):
        add("PROMPT_INJECTION", CRITICAL, "The rewrite contains model or instruction text.")

    missing, extra = src.citations - out.citations, out.citations - src.citations
    if missing or extra:
        same_section = bool({_base(c) for c in missing} & {_base(c) for c in extra})
        add("SUBSECTION" if same_section else "STATUTE", CRITICAL,
            f"Citations changed. Missing: {sorted(missing)}. Added: {sorted(extra)}.")
    if src.acts != out.acts:
        add("STATUTE", CRITICAL,
            f"Acts changed. Missing: {sorted(src.acts - out.acts)}. "
            f"Added: {sorted(out.acts - src.acts)}.")

    for check, name in (("AMOUNT", "amounts"), ("AMOUNT", "percents"),
                        ("DEADLINE", "durations"), ("DATE", "dates"),
                        ("PARTY", "parties"), ("DEONTIC", "deontic"),
                        ("OPERATIVE", "outcomes"), ("COURT", "courts")):
        before, after = getattr(src, name), getattr(out, name)
        if before != after:
            add(check, CRITICAL,
                f"{name.capitalize()} changed. Missing: {sorted(before - after)}. "
                f"Added: {sorted(after - before)}.")

    # Matching sets cannot show who did what when several outcomes or types of
    # legal force appear together, so a person must check.
    if len(src.outcomes) > 1:
        add("OPERATIVE", REVIEW, "Several outcomes appear. Check which court made each order.")
    if len(src.deontic) > 1:
        add("DEONTIC", REVIEW, "Several duties or rights appear. Check who each applies to.")

    if _CONDITION.search(source) and not _CONDITION.search(candidate) \
            and not _STRICT.search(candidate):
        add("CONDITION", CRITICAL, "A condition or exception is missing.")
    elif _ONLY_IF.search(source) and not _STRICT.search(candidate):
        add("CONDITION", CRITICAL, "'Only if' was weakened.")
    elif _STRICT.search(source) and not _STRICT.search(candidate):
        add("CONDITION", REVIEW, "A strict condition was reworded. Check its meaning.")
    elif _CONDITION.search(candidate) and not _CONDITION.search(source) \
            and not _STRICT.search(source):
        add("CONDITION", REVIEW, "The rewrite adds a condition.")

    if _ONLY_IF.search(candidate) and not _STRICT.search(source):
        add("LOGICAL_SCOPE", CRITICAL, "The rewrite adds 'only if'.")
    if (_has("or", source) and not _has("or", candidate)
            and _has("and", candidate) and not _has("and", source)):
        add("LOGICAL_SCOPE", CRITICAL, "'Or' was changed to 'and'.")
    if (_has("and", source) and not _has("and", candidate)
            and _has("or", candidate) and not _has("or", source)):
        add("LOGICAL_SCOPE", CRITICAL, "'And' was changed to 'or'.")

    if _ASSERTED.search(source) and not _ATTRIBUTED.search(candidate):
        add("ATTRIBUTION", CRITICAL, "A party's claim is now stated as fact.")
    if _COURT_SPEAKS.search(candidate) and not _COURT_IN_SOURCE.search(source):
        if _ASSERTED.search(source):
            add("ATTRIBUTION", CRITICAL, "A claim is now credited to the court.")
        else:
            add("ATTRIBUTION", REVIEW, "The rewrite adds the court as the speaker.")

    if _NEGATION.search(source) and not _NEGATION.search(candidate):
        add("NEGATION", CRITICAL, "A negative is missing.")
    elif _NEGATION.search(candidate) and not _NEGATION.search(source):
        add("NEGATION", REVIEW, "The rewrite adds a negative.")

    added = [w for w in _RELIEF if _has(w, candidate) and not _has(w, source)]
    if added:
        add("UNSUPPORTED_ADDITION", CRITICAL, f"Not in the source: {added}.")

    if len(source.split()) >= 25 and len(candidate.split()) < 0.35 * len(source.split()):
        add("COMPRESSION", REVIEW, "The rewrite is much shorter. Check for missing details.")

    if any(f.severity == CRITICAL for f in findings):
        verdict = "REJECT"
    else:
        verdict = "REVIEW" if findings else "PASS"
    return Report(verdict, tuple(findings))
