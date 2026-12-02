"""Simplify text one unit at a time, keeping the original when a check fails."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from . import glossary
from .kb import public_transitions, resolve
from .llm import InvalidOutput, Model
from .nlp import classify, split_sentences
from .verify import verify

MAX_ATTEMPTS = 2
# Longer units could push the prompt past the model's context window, which
# would silently drop part of the text. They keep their original wording.
MAX_UNIT_CHARS = 4000
MAX_CONTEXT_CHARS = 1200
TARGET_GRADE = 9


@dataclass
class UnitResult:
    ordinal: int
    start: int
    end: int
    role: str
    role_needs_review: bool
    role_reason: str | None
    source: str
    final: str
    # MACHINE_PASSED, NEEDS_REVIEW or ORIGINAL_RETAINED. None of these means
    # the text has been approved. Only a human reviewer can approve it.
    disposition: str
    reasons: list[str] = field(default_factory=list)
    unresolved_citations: list[str] = field(default_factory=list)
    attempts: list[dict] = field(default_factory=list)
    grade: float | None = None


def _syllables(word: str) -> int:
    word = word.lower()
    count = len(re.findall(r"[aeiouy]+", word))
    if word.endswith("e") and not word.endswith("le") and count > 1:
        count -= 1
    return max(1, count)


def fkgl(text: str) -> float | None:
    """Flesch-Kincaid grade using a fixed syllable rule (fkgl-1).

    Scores are repeatable, but cannot be compared with the paper's scores
    because the paper's scoring code was not available.
    """
    words = re.findall(r"[A-Za-z]+(?:['’][A-Za-z]+)?", text)
    sentences = len(split_sentences(text))
    if not words or not sentences:
        return None
    syllables = sum(_syllables(w) for w in words)
    return round(0.39 * len(words) / sentences + 11.8 * syllables / len(words) - 15.59, 2)


def _context(session: Session, text: str) -> tuple[list[dict], list[str]]:
    statutes, unresolved = resolve(session, text)
    context = []
    for s in statutes:
        item = {"act": s.act_name, "section": s.section, "title": s.title}
        if s.text and len(s.text) <= MAX_CONTEXT_CHARS:
            item["text"] = s.text
        mappings = [{"new_act": t.new_act, "new_section": t.new_ref}
                    for t in public_transitions(session, s)]
        if mappings:
            item["new_law_for_background_only"] = mappings
        context.append(item)
    # Plain meanings of legal words in the sentence, to help explain them.
    words = glossary.find(text, limit=6)
    if words:
        context.append({"plain_meanings_of_legal_words": words})
    return context, unresolved


def simplify_unit(session: Session, model: Model, source: str, ordinal: int = 0,
                  start: int = 0) -> UnitResult:
    role = classify(source)
    context, unresolved = _context(session, source)
    result = UnitResult(
        ordinal=ordinal, start=start, end=start + len(source), role=role.name,
        role_needs_review=role.needs_review, role_reason=role.reason,
        source=source, final=source, disposition="ORIGINAL_RETAINED",
        unresolved_citations=unresolved)

    if len(source) > MAX_UNIT_CHARS:
        result.reasons = ["Too long to simplify safely."]
        result.grade = fkgl(source)
        return result

    problems: list[str] = []
    for number in range(1, MAX_ATTEMPTS + 1):
        try:
            candidate = model.rewrite(source, role.name, context, problems)
        except InvalidOutput as error:
            problems = [str(error)]
            result.attempts.append({"attempt": number, "candidate": None,
                                    "verdict": "INVALID", "problems": problems})
            continue
        if candidate is None:
            problems = ["The model said it could not simplify this safely."]
            result.attempts.append({"attempt": number, "candidate": None,
                                    "verdict": "DECLINED", "problems": problems})
            break

        report = verify(source, candidate)
        problems = [f"{f.check}: {f.message}" for f in report.findings]
        result.attempts.append({"attempt": number, "candidate": candidate,
                                "verdict": report.verdict, "problems": problems})
        if report.verdict == "REJECT":
            continue

        result.final = candidate
        result.reasons = list(problems)
        if role.needs_review:
            result.reasons.append(f"ROLE: {role.reason}")
        if unresolved:
            result.reasons.append(f"CITATION: Could not match {unresolved} to one Act.")
        grade = fkgl(candidate)
        if grade is not None and grade > TARGET_GRADE:
            result.reasons.append(f"READABILITY: Grade {grade} is above {TARGET_GRADE}.")
        result.disposition = "NEEDS_REVIEW" if result.reasons else "MACHINE_PASSED"
        result.grade = grade
        return result

    result.reasons = problems
    result.grade = fkgl(source)
    return result


def simplify_text(session: Session, model: Model, text: str) -> list[UnitResult]:
    """Return one result per sentence, in the original order."""
    return [simplify_unit(session, model, s.text, i, s.start)
            for i, s in enumerate(split_sentences(text))]
