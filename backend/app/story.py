"""Write the SIMPLIFIED version: the whole judgment told as a short story.

Chapters are written from the ORIGINAL text, not from the rewritten parts, so
mistakes in those rewrites are not repeated. A summary can leave details out,
so these checks mainly look for details that were ADDED. They do not
understand meaning, and can miss mistakes such as two people being swapped.
A reviewer checks the parts, not the story, so it is never "reviewed".
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date

from .extract import _NUM, extract
from .llm import InvalidOutput
from .nlp import split_sentences
from .verify import _ASSERTED, _ATTRIBUTED, _META

STORY_VERSION = "story-3"
CHAPTER_CHARS = 3000
# A longer single part could be cut off by the model, so it is never sent.
MAX_CHAPTER_CHARS = 5000
MAX_ATTEMPTS = 3

_FEELINGS = re.compile(
    r"\b(?:angry|anger|furious|sad|sadly|happy|happily|joy|scared|afraid|fear(?:ed|ful)?|"
    r"worried|anxious|shocked|shocking|heartbroken|desperate|desperately|greedy|jealous|"
    r"cruel|evil|brave|bravely|relieved|proud|ashamed|lonely|cried|wept|tears|smiled|"
    r"shouted|whispered|unfortunately|luckily|tragic|tragically)\b", re.I)
# What a case is about. If a story uses a word from a group, the judgment must
# use one too. A trial story called licence dues "tax", a word the judgment
# never used. Each group includes similar words, so "lessee" can become "tenant".
_SUBJECTS = {name: re.compile(rf"\b(?:{words})", re.I) for name, words in {
    "tax": r"tax|excise|customs duty|cess\b|assessee",
    "rent": r"rent(?:s|al|ed)?\b|lease|lessee|lessor|tenan|landlord|evict",
    "loan": r"loan|lend|borrow|mortgag|debt|creditor",
    "killing": r"murder|kill|homicide|manslaughter",
    "theft": r"theft|thie[fv]|steal|stole|robb|burgl|dacoit",
    "cheating": r"cheat|fraud|deceiv|dishonest|forg(?:e[dr]?|ing|ery)\b|fabricat",
    "sexual offence": r"rape|sexual|molest|modesty",
    "marriage": r"marri|divorc|husband|wife|wives|spouse|matrimon|dowry",
    "children": r"custody of (?:the )?(?:child|minor)|adopt(?:ed|ion) (?:child|son|daughter)",
    "inheritance": r"inherit|\bheirs?\b|legatee|succession|testator|bequ",
    "insurance": r"insur",
    "bribery": r"brib|corrupt|gratification",
    "crime": r"crim(?:e|inal)|offence|accused|prosecut|convict|police",
    "prison": r"prison|jail|imprison|incarcerat|detention|detenu|sentenced",
    "bankruptcy": r"bankrupt|insolven|liquidat|winding up",
    "accident": r"accident|collision|negligen",
}.items()}
# A consequence must be in this chapter's source, not just somewhere else.
_CONSEQUENCES = {name: re.compile(words, re.I) for name, words in {
    "fine or penalty": r"\bfines\b|\bfined\b|\ba fine\b|\bpenalt|\bpenali[sz]|\bfine of\b|\bwith fine\b",
    "compensation or damages": r"\bcompensat|\bdamages\b",
    "bail": r"\bbail\b",
    "refund": r"\brefund",
    "injunction": r"\binjunct",
}.items()}
_PAGE_MARK = re.compile(r"\b\d+\s*\|\s*P\s*a\s*g\s*e\b", re.I)
_SMALL = set("a an and are as at be but by for from had has have how in into is it its more new "
             "no not of on or out over that the their then this to under was were what when "
             "where which who why with about after before begins began ends ended happened "
             "happens case story".split())
_QUOTE = re.compile(r"[“\"]([^”\"]{3,})[”\"]")
_KNOWN = set((
    "january february march april may june july august september october november december "
    "monday tuesday wednesday thursday friday saturday sunday india indian court supreme high "
    "judge judges justice act section article rule order constitution the state government "
    "english").split())


def group_parts(units: Sequence) -> list[list]:
    """Put every part, in order, into exactly one chapter."""
    groups: list[list] = []
    size = 0
    for unit in units:
        if not groups or size + len(unit.source) > CHAPTER_CHARS:
            groups.append([])
            size = 0
        groups[-1].append(unit)
        size += len(unit.source)
    return groups


def _numbers(text: str) -> set[str]:
    joined = re.sub(r"(?<=\d),(?=\d)", "", text)
    found = {n.lstrip("0") or "0" for n in re.findall(r"\d+", joined)}
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in _NUM and word not in ("a", "an"):
            found.add(str(_NUM[word]))
    return found


def _dates(text: str) -> set[str]:
    """Return dates in one format. Indian numeric dates put the day first."""
    found = set()
    for value in extract(text).dates:
        m = re.fullmatch(r"(\d{1,2})-(\d{1,2})-(\d{4})", value)
        if m:
            try:
                value = date(int(m[3]), int(m[2]), int(m[1])).isoformat()
            except ValueError:
                pass  # not a real date, so keep it as written
        found.add(value)
    return found


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _added_names(text: str, whole: str) -> list[str]:
    """Find capitalised words that are nowhere in the judgment.

    The first word of a sentence is skipped, because it is always capitalised.
    """
    known = set(re.findall(r"[a-z]+", whole.lower())) | _KNOWN
    added = set()
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for word in re.findall(r"\b[A-Z][a-z]{2,}\b", sentence.partition(" ")[2]):
            if word.lower() not in known:
                added.add(word)
    return sorted(added)


def check_story(source: str, story: str, whole: str, orders: str = "") -> list[str]:
    """Return the problems found.

    `source` is the chapter's original text, `whole` is the whole judgment, and
    `orders` is the text of the chapter's parts marked as court orders.
    """
    problems = []
    src, out, everything = extract(source), extract(story), extract(whole)

    for name, label in (("citations", "section numbers"), ("amounts", "amounts"),
                        ("percents", "percentages"), ("durations", "time periods"),
                        ("outcomes", "court results")):
        added = getattr(out, name) - getattr(src, name)
        if added:
            problems.append(f"Added {label} that are not in the source: {sorted(added)}.")
    added_dates = _dates(story) - _dates(source)
    if added_dates:
        problems.append(f"Added dates that are not in the source: {sorted(added_dates)}.")
    added_numbers = _numbers(story) - _numbers(source)
    if added_numbers:
        problems.append(f"Added numbers that are not in the source: {sorted(added_numbers)}.")

    # An earlier chapter may have introduced these, so check the whole judgment.
    for name, label in (("acts", "laws"), ("courts", "courts"), ("parties", "parties")):
        added = getattr(out, name) - getattr(everything, name)
        if added:
            problems.append(f"Added {label} that are not in the judgment: {sorted(added)}.")
    names = _added_names(story, whole)
    if names:
        problems.append(f"Added names that are not in the judgment: {names}.")

    for groups, text, where in ((_SUBJECTS, whole + " " + source, "judgment"),
                                (_CONSEQUENCES, source, "source")):
        for name, pattern in groups.items():
            found = pattern.search(story)
            if found and not pattern.search(text):
                problems.append(f"Uses '{found[0]}' ({name}), but the {where} does not mention "
                                "it. Use the source's own words.")

    plain_source = _plain(source)
    if any(_plain(q) not in plain_source for q in _QUOTE.findall(story)):
        problems.append("Added a quotation that is not in the source. Do not use quotation marks.")
    allowed = {m.lower() for m in _FEELINGS.findall(source)}
    feelings = sorted({m.lower() for m in _FEELINGS.findall(story)} - allowed)
    if feelings:
        problems.append(f"Added feelings or drama that are not in the source: {feelings}.")

    if _ASSERTED.search(source) and not _ATTRIBUTED.search(story):
        problems.append("The source reports a claim. Say who claimed, argued or said it.")
    missing = extract(orders).outcomes - out.outcomes
    if missing:
        problems.append(f"Left out this court's result: {sorted(missing)}. Use the same word "
                        "as the source, such as allowed, dismissed or set aside.")
    if _META.search(story):
        problems.append("Contains text about the AI or its instructions.")
    words, source_words = len(story.split()), len(source.split())
    if words < 8 and source_words >= 25:
        problems.append("Too short to tell this part of the story.")
    if source_words >= 40 and words > 1.2 * source_words:
        problems.append("Longer than the source. Make it shorter and add nothing.")
    return problems


def clean_heading(heading: str, source: str, story: str, whole: str) -> str | None:
    """Return the heading in sentence case, or None if it adds anything.

    Every main word must be in the checked chapter or its source, so a heading
    cannot add a person or event.
    """
    heading = " ".join(heading.split())
    if not heading or len(heading) > 90:
        return None
    known = {w[:5] for w in re.findall(r"[a-z]+", f"{source} {story}".lower())}
    if any(w not in _SMALL and w[:5] not in known
           for w in re.findall(r"[a-z]+", heading.lower())):
        return None
    ignore = ("The source reports", "Too short")
    if [p for p in check_story(source, f"{heading}.", whole) if not p.startswith(ignore)]:
        # Title case can look like added names, so check the lower-case form too.
        if [p for p in check_story(source, f"{heading.lower()}.", whole)
                if not p.startswith(ignore)]:
            return None
    words = heading.split()
    # Keep a capital only where the judgment never writes the word without one.
    return " ".join([words[0][:1].upper() + words[0][1:]] + [
        w.lower() if re.search(rf"\b{re.escape(w.lower().strip('.,:;'))}\b", f"{whole} {story}")
        or w.lower() in _SMALL or w not in f"{whole} {story}" else w for w in words[1:]])


def write_chapter(model, title: str, group: list, whole: str, position: str) -> dict:
    """Write one chapter. If no attempt passes the checks, use the original text.

    Earlier chapters are not sent, because the model repeated them.
    """
    source = "\n".join(u.source for u in group)
    sent = _PAGE_MARK.sub(" ", source)
    orders = "\n".join(u.source for u in group if u.role == "OPERATIVE")
    chapter = {"first": group[0].ordinal, "last": group[-1].ordinal, "title": None,
               "text": source, "original": True, "attempts": 0, "problems": []}
    if len(source) > MAX_CHAPTER_CHARS:
        chapter["problems"] = ["This part is too long to summarise safely."]
        return chapter

    problems: list[str] = []
    for number in range(1, MAX_ATTEMPTS + 1):
        chapter["attempts"] = number
        data = {"case_title": title, "source_text": sent}
        if position:
            data["chapter"] = position
        if problems:
            data["problems_to_fix"] = problems
        try:
            heading, story = model.tell_story(data, attempt=number)
        except InvalidOutput as error:
            problems = [str(error)]
            continue
        problems = check_story(sent, story, whole, orders)
        if not problems:
            # The model reads the story back against the source. It is the same
            # model, so this adds to the rules above and does not replace them.
            sentences = [s.text for s in split_sentences(story)]
            try:
                unsupported = model.find_unsupported(sent, sentences)
            except InvalidOutput as error:
                problems = [str(error)]
                continue
            problems = [f"Not supported by the source: {sentences[n - 1]!r} ({reason})"
                        for n, reason in unsupported]
        if not problems:
            # A bad heading is left out, but does not reject a good chapter.
            chapter["title"] = clean_heading(heading, sent, story, whole)
            return chapter | {"text": story, "original": False}
    chapter["problems"] = problems
    return chapter
