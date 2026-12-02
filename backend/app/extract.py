"""Deterministic extraction of legally significant details.

These rules find known patterns. Finding nothing does not prove that a detail
is absent, so callers must not treat an empty result as legal clearance.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

RULES_VERSION = "extract-3"

ACT_PATTERNS = {
    "IPC": r"Indian Penal Code|\bI\.?P\.?C\b",
    "BNS": r"Bharatiya Nyaya Sanhita|\bBNS\b",
    "CrPC": r"Code of Criminal Procedure|Criminal Procedure Code|\bCr\.?\s?P\.?C\b",
    "BNSS": r"Bharatiya Nagarik Suraksha Sanhita|\bBNSS\b",
    "IEA": r"(?:Indian )?Evidence Act",
    "BSA": r"Bharatiya Sakshya Adhiniyam|\bBSA\b",
    "CPC": r"Code of Civil Procedure|Civil Procedure Code|\bC\.?P\.?C\b",
    "NI": r"Negotiable Instruments Act",
    "IDA": r"(?:Indian )?Divorce Act",
    "HMA": r"Hindu Marriage Act",
    "COMPANIES": r"Companies Act",
    "RTI": r"Right to Information Act|\bRTI Act\b",
    "MVA": r"Motor Vehicles Act",
    "WILDLIFE": r"Wild\s?life \(?Protection\)? Act",
    "EPA": r"Environment \(?Protection\)? Act",
    "BDA": r"Biological Diversity Act",
    "FCA": r"Forest \(?Conservation\)? Act",
    "CONSTITUTION": r"\bConstitution\b",
}

# A digit is mandatory. The source corpus contains corrupted names such as
# "Section K. Hirajee", which must never be read as a citation.
_SEC = r"\d+(?:-?[A-Z]{1,2}\b)?(?:\s?\([0-9A-Za-z]{1,4}\))*"
_CITE = re.compile(
    rf"\b(?P<kind>sections?|secs?\.|ss?\.|u/s\.?|articles?|arts?\.)\s*"
    rf"(?P<list>{_SEC}(?:\s*(?:,\s*and|,|and|&|or|to|read with|r/w)\s*{_SEC})*)",
    re.I,
)

_ORDER_RULE = re.compile(
    rf"\bOrder\s+([IVXLC]+|\d+),?\s+(?:Rules?|r\.)\s*"
    rf"({_SEC}(?:\s*(?:,\s*and|,|and|&|or)\s*{_SEC})*)", re.I)

_SCALE = {"thousand": 1_000, "lakh": 100_000, "lac": 100_000,
          "million": 1_000_000, "crore": 10_000_000}
_AMOUNT = re.compile(
    r"(?:\bRs\b|\bINR\b|\bRupees\b|₹)[\s.,]*(\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(thousand|lakh|lac|million|crore)s?\b)?", re.I)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per\s?cent\b)", re.I)

_NUM = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_NUM |= {"a": 1, "an": 1, "thirty": 30, "forty": 40, "sixty": 60, "ninety": 90}
_DURATION = re.compile(
    rf"\b(\d+|{'|'.join(sorted(_NUM, key=len, reverse=True))})[\s-]+"
    r"(day|week|month|year)s?\b", re.I)

_MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october "
    "november december".split(), 1)}
_M = "|".join(_MONTHS)
_DATES = (
    re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:day of\s+)?(?P<m>{_M}),?\s+(?P<y>\d{{4}})\b", re.I),
    re.compile(rf"\b(?P<m>{_M})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>\d{{4}})\b", re.I),
)
# Indian numeric dates are day-first. Kept raw because the order is a convention.
_NUMERIC_DATE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{4}\b")

PARTY_WORDS = ("appellant", "respondent", "petitioner", "accused", "plaintiff",
               "defendant", "complainant", "applicant", "prosecution",
               "claimant", "assessee")

_PROHIBIT = re.compile(
    r"\b(?:shall|must|may|can)\s+not\b|\bcannot\b|\b(?:prohibited|barred|restrained)\s+from\b"
    r"|\bforbidden\b|\bnot\s+(?:allowed|permitted|entitled)\s+to\b")
_OBLIGE = re.compile(
    r"\b(?:shall|must)\b|\b(?:is|are|was|were)\s+(?:required|directed|ordered|bound|liable)\s+to\b"
    r"|\b(?:has|have|had)\s+to\b")
_ENTITLE = re.compile(r"\bentitled\s+to\b|\bhas\s+(?:a|the)\s+right\s+to\b")
# Lower case only, so that the month "May" is not read as permission.
_PERMIT = re.compile(r"\bmay\b|\b(?:permitted|allowed)\s+to\b")

OUTCOMES = {
    "DISMISSED": r"\bdismiss(?:ed|es|ing)?\b|\breject(?:ed|s)?\b|\b(?:appeal|petition)s?\s+fails?\b",
    "ALLOWED": r"\ballow(?:s|ed)?\b(?!\s+to\b)|\b(?:appeal|petition)s?\s+succeeds?\b",
    "SET_ASIDE": r"\bquash(?:ed|es)?\b|\b(?:set|sets|setting)\s+aside\b|\bcancell?ed\b|\boverturn(?:ed|s)?\b",
    "REMANDED": r"\bremand(?:ed|s)?\b|\bremitted\b|\b(?:sent|sends?)\s+back\b",
    "AFFIRMED": r"\baffirm(?:ed|s)?\b|\bupheld\b|\bupholds?\b|\bconfirm(?:ed|s)?\b|\bcontinues?\s+to\s+apply\b",
    "MODIFIED": r"\bmodif(?:y|ies|ied)\b|\bvaried\b",
    "CONVICTED": r"\bconvict(?:ed|s|ion)\b|\bfound\s+guilty\b",
    "ACQUITTED": r"\bacquit(?:ted|s|tal)?\b|\bnot\s+guilty\b",
}
_OUTCOMES = {k: re.compile(v, re.I) for k, v in OUTCOMES.items()}

# Named courts. A rewrite that turns "the reference Court" into "the court"
# loses which court acted. Plain "court" is deliberately not listed.
_COURTS = {k: re.compile(v, re.I) for k, v in {
    "SUPREME_COURT": r"\bsupreme court\b",
    "HIGH_COURT": r"\bhigh court\b",
    "TRIAL_COURT": r"\btrial (?:court|judge)\b",
    "SESSIONS_COURT": r"\bsessions (?:court|judge)\b",
    "REFERENCE_COURT": r"\breference court\b",
    "TRIBUNAL": r"\btribunal\b",
    "MAGISTRATE": r"\bmagistrate\b",
    "LOWER_COURT": r"\b(?:lower|subordinate|appellate) courts?\b|\bcourts? below\b",
}.items()}


@dataclass(frozen=True)
class Details:
    citations: frozenset[str] = field(default_factory=frozenset)
    acts: frozenset[str] = field(default_factory=frozenset)
    amounts: frozenset[str] = field(default_factory=frozenset)
    percents: frozenset[str] = field(default_factory=frozenset)
    durations: frozenset[str] = field(default_factory=frozenset)
    dates: frozenset[str] = field(default_factory=frozenset)
    parties: frozenset[str] = field(default_factory=frozenset)
    deontic: frozenset[str] = field(default_factory=frozenset)
    outcomes: frozenset[str] = field(default_factory=frozenset)
    courts: frozenset[str] = field(default_factory=frozenset)


def _number(value: str) -> str:
    return format(Decimal(value.replace(",", "")).normalize(), "f")


def citations(text: str) -> frozenset[str]:
    found = set()
    for match in _CITE.finditer(text):
        prefix = "Art" if match["kind"].lower().startswith("art") else "S"
        for section in re.findall(_SEC, match["list"], re.I):
            found.add(f"{prefix}:{re.sub(r'[\\s-]', '', section)}")
    # Civil Procedure Code references such as "Order XXXIX Rule 1". These are
    # not sections. Numerals are kept as written, so XXXIX and 39 do not match.
    for order, rules in _ORDER_RULE.findall(text):
        for rule in re.findall(_SEC, rules, re.I):
            found.add(f"Order:{order.upper()} Rule {re.sub(r'[\\s-]', '', rule)}")
    return frozenset(found)


def acts(text: str) -> frozenset[str]:
    return frozenset(k for k, p in ACT_PATTERNS.items() if re.search(p, text))


def amounts(text: str) -> frozenset[str]:
    found = set()
    for value, scale in _AMOUNT.findall(text):
        number = Decimal(_number(value)) * _SCALE.get(scale.lower(), 1)
        found.add(format(number.normalize(), "f"))
    return frozenset(found)


def durations(text: str) -> frozenset[str]:
    found = set()
    for value, unit in _DURATION.findall(text):
        number = int(value) if value.isdigit() else _NUM[value.lower()]
        found.add(f"P{number}{unit[0].upper()}")
    return frozenset(found)


def dates(text: str) -> frozenset[str]:
    found = {re.sub(r"[./-]", "-", d) for d in _NUMERIC_DATE.findall(text)}
    for pattern in _DATES:
        for m in pattern.finditer(text):
            found.add(f"{int(m['y']):04d}-{_MONTHS[m['m'].lower()]:02d}-{int(m['d']):02d}")
    return frozenset(found)


def deontic(text: str) -> frozenset[str]:
    """Return every type of legal force found, not just the strongest one."""
    found = set()
    # Remove each match so "shall not" is not also counted as "shall".
    for label, pattern in (("PROHIBITION", _PROHIBIT), ("OBLIGATION", _OBLIGE),
                           ("ENTITLEMENT", _ENTITLE), ("PERMISSION", _PERMIT)):
        text, count = pattern.subn(" ", text)
        if count:
            found.add(label)
    return frozenset(found)


def extract(text: str) -> Details:
    return Details(
        citations=citations(text),
        acts=acts(text),
        amounts=amounts(text),
        percents=frozenset(_number(p) for p in _PERCENT.findall(text)),
        durations=durations(text),
        dates=dates(text),
        parties=frozenset(p for p in PARTY_WORDS if re.search(rf"\b{p}s?\b", text, re.I)),
        deontic=deontic(text),
        outcomes=frozenset(k for k, p in _OUTCOMES.items() if p.search(text)),
        courts=frozenset(k for k, p in _COURTS.items() if p.search(text)),
    )
