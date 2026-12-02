"""Write the full summary: the whole judgment in one easy block of paragraphs.

It is written from the SIMPLIFIED version's chapters (or, where a chapter kept
the court's own words, from the plain-English parts), together with the court's
orders in its own words, so the result keeps the court's exact outcome.

The checks are lighter than for the chapters, because this is a fun app: a
summary that still has a problem after every attempt is shown with a note,
instead of being thrown away. Nobody checks it by hand.
"""
from __future__ import annotations

import re

from .extract import extract
from .llm import InvalidOutput
from .story import _added_names, check_story

SUMMARY_VERSION = "summary-2"
MAX_ATTEMPTS = 3
# Text sent in one request. Longer judgments are summarised in pieces first.
BATCH_CHARS = 9000
MAX_ORDER_CHARS = 2500
# Words a summary may use to name a law or court even if the judgment only
# uses a short form, such as "Indian Penal Code" for "IPC".
LAW_WORDS = set("""penal code criminal procedure civil evidence indian india police supreme
high court district sessions magistrate constitution republic""".split())
# "a lower court" is a fair way to describe the court below.
GENERAL_COURTS = {"LOWER_COURT"}
SENTENCES_PER_PARAGRAPH = 3


def story_parts(chapters: list[dict], units: list) -> list[str]:
    """The judgment retold in order, one piece per chapter."""
    by_ordinal = {u.ordinal: u for u in units}
    parts = []
    for c in chapters:
        if c["original"]:
            # Use the plain-English parts instead of the court's own words.
            text = " ".join(by_ordinal[i].final for i in range(c["first"], c["last"] + 1)
                            if i in by_ordinal)
        else:
            text = c["text"]
        parts.append(" ".join(text.split()))
    return parts


def _batches(parts: list[str]) -> list[list[str]]:
    batches: list[list[str]] = [[]]
    for part in parts:
        if batches[-1] and sum(map(len, batches[-1])) + len(part) > BATCH_CHARS:
            batches.append([])
        batches[-1].append(part[:BATCH_CHARS])
    return batches


def check_summary(summary: str, whole: str, orders: str) -> list[str]:
    """Problems with details the summary ADDED, or a court result it left out."""
    # Only the "added" checks apply: a summary always leaves things out.
    ignore = ("Too short", "Longer than the source", "The source reports",
              "Left out this court's result", "Added names", "Added courts")
    problems = [p for p in check_story(whole, summary, whole) if not p.startswith(ignore)]
    names = [n for n in _added_names(summary, whole) if n.lower() not in LAW_WORDS]
    if names:
        problems.append(f"Added names that are not in the judgment: {names}.")
    courts = extract(summary).courts - extract(whole).courts - GENERAL_COURTS
    if courts:
        problems.append(f"Added courts that are not in the judgment: {sorted(courts)}.")
    missing = extract(orders).outcomes - extract(summary).outcomes
    if missing:
        problems.append(f"Left out the court's result: {sorted(missing)}. Use the court's own "
                        "word, such as allowed, dismissed or set aside, and explain it.")
    if len(summary.split()) < 60:
        problems.append("Too short. Tell the whole case from beginning to end.")
    return problems


def _write(model, title: str, parts: list[str], orders: str, whole: str,
           piece: str | None) -> tuple[str, list[str], int]:
    """Return the best text, its remaining problems and the attempts used."""
    problems: list[str] = []
    text = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        data = {"case_title": title, "parts": parts}
        if orders and not piece:
            data["court_orders"] = orders
        if piece:
            data["piece"] = piece
        if problems:
            data["problems_to_fix"] = problems
        try:
            text = model.write_summary(data, attempt=attempt)
        except InvalidOutput as error:
            problems = [str(error)]
            continue
        problems = check_summary(text, whole, "" if piece else orders)
        if piece:  # a piece is not the whole story, so it can be short
            problems = [p for p in problems if not p.startswith(("Too short", "Left out"))]
        if not problems:
            return text, [], attempt
    return text, problems, MAX_ATTEMPTS


def write_summary(model, title: str, chapters: list[dict], units: list) -> dict:
    whole = title + "\n" + "\n".join(u.source for u in units)
    orders = "\n".join(u.source for u in units if u.role == "OPERATIVE")[:MAX_ORDER_CHARS]
    parts = story_parts(chapters, units)
    batches = _batches(parts)
    attempts = 0
    if len(batches) > 1:
        # Too long for one request: summarise each piece, then the pieces.
        pieces = []
        for number, batch in enumerate(batches, 1):
            text, _, used = _write(model, title, batch, orders, whole,
                                   f"{number} of {len(batches)}")
            attempts += used
            pieces.append(text or " ".join(batch)[:1500])
        parts = pieces
    text, problems, used = _write(model, title, parts, orders, whole, None)
    if not text:
        raise InvalidOutput("No summary could be written.")
    return {"paragraphs": paragraphs_of(text), "problems": problems,
            "attempts": attempts + used}


def paragraphs_of(text: str) -> list[str]:
    """Split the summary into short paragraphs that are easy to read.

    The model often returns one long block. Then every few sentences become a
    paragraph, and "In the end, ..." always starts the last one.
    """
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    if len(paragraphs) > 1:
        return paragraphs
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", paragraphs[0] if paragraphs else "")
    end = next((i for i, x in enumerate(sentences) if x.lower().startswith("in the end")),
               len(sentences))
    body, last = sentences[:end], sentences[end:]
    grouped = [" ".join(body[i:i + SENTENCES_PER_PARAGRAPH])
               for i in range(0, len(body), SENTENCES_PER_PARAGRAPH)]
    return grouped + ([" ".join(last)] if last else [])
