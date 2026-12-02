import json
from pathlib import Path

import pytest

from app.extract import acts, amounts, citations, dates, deontic, durations
from app.verify import verify

FIXTURES = json.loads(
    (Path(__file__).parent / "acceptance_fixtures.json").read_text(encoding="utf-8"))

# Fixture labels that differ from the check names used in the code. Every
# listed check must fire, so a rejection for an unrelated reason still fails.
EXPECTED_CHECKS = {
    "CONDITION_DEADLINE": {"CONDITION", "DEADLINE"},
    "CURRENT_ORDER": {"OPERATIVE"},
}


@pytest.mark.parametrize("case", FIXTURES, ids=lambda c: f"{c['id']}-{c['check']}")
def test_acceptance_fixture(case):
    report = verify(case["source"], case["candidate"])
    if case["expected"] == "REJECT":
        assert report.verdict == "REJECT", report
        critical = {f.check for f in report.findings if f.severity == "critical"}
        assert EXPECTED_CHECKS.get(case["check"], {case["check"]}) <= critical, report
    else:
        assert report.verdict == "PASS", report


def test_all_fourteen_fixtures_are_loaded():
    assert [c["id"] for c in FIXTURES] == [f"T{i:02d}" for i in range(1, 15)]


def test_corrupted_names_are_not_citations():
    assert citations("H. K. Puri, Section K. Hirajee and Section Mitra") == set()


@pytest.mark.parametrize("text,expected", [
    ("Sections 420, 468 and 471 of the Indian Penal Code", {"S:420", "S:468", "S:471"}),
    ("Section 92(2) of the Code", {"S:92(2)"}),
    ("section 65B of the Evidence Act", {"S:65B"}),
    ("Article 226 of the Constitution", {"Art:226"}),
])
def test_citations(text, expected):
    assert citations(text) == expected


def test_criminal_and_civil_procedure_codes_are_distinct():
    assert acts("under the Cr.P.C.") == {"CrPC"}
    assert acts("under the C.P.C.") == {"CPC"}


@pytest.mark.parametrize("text,expected", [
    ("Rs. 2,00,000", {"200000"}),
    ("Rs, 500", {"500"}),
    ("INR 2 lakh", {"200000"}),
    ("₹1.5 crore", {"15000000"}),
    ("Rs, only", set()),
])
def test_amounts(text, expected):
    assert amounts(text) == expected


def test_equivalent_dates_and_durations_match():
    assert dates("13th December, 1973") == dates("December 13, 1973") == {"1973-12-13"}
    assert durations("within eight weeks") == durations("within 8 weeks") == {"P8W"}


def test_month_of_may_is_not_permission():
    assert deontic("The order was made on 12 May 1959.") == set()
    assert deontic("The accused shall not leave.") == {"PROHIBITION"}


@pytest.mark.parametrize("source,safe", [
    ("The petitioner is entitled to interim relief, subject to depositing the disputed amount within two weeks.",
     "The petitioner is entitled to interim relief only if the disputed amount is deposited within two weeks."),
    ("The appeal is dismissed, and the order of the trial court is affirmed.",
     "The appeal is rejected, and the trial court's order will continue to apply."),
])
def test_safe_rewrites_are_not_rejected(source, safe):
    assert verify(source, safe).verdict != "REJECT"


# Real qwen3:4b output for Sukh Deo Narain v. State of Rajasthan [1984] INSC 124.
# The first rewrite passed under verify-1.
@pytest.mark.parametrize("source,rewrite,verdict", [
    ("Even the alleged common questions are not stated.",
     "The court says the common questions that were supposed to be shared are not listed.",
     "REJECT"),
    ("Nothing else is mentioned.",
     "The court found no other issues were mentioned.", "REVIEW"),
])
def test_court_is_not_added_as_the_speaker(source, rewrite, verdict):
    report = verify(source, rewrite)
    assert report.verdict == verdict
    assert "ATTRIBUTION" in {f.check for f in report.findings}


def test_we_can_become_the_court():
    report = verify("We think the evidence is weak.", "The court thinks the evidence is weak.")
    assert report.verdict == "PASS"


def test_swapped_court_outcomes_never_pass():
    report = verify("The High Court dismissed the petition. We allow the appeal.",
                    "The High Court allowed the petition. We dismiss the appeal.")
    assert report.verdict != "PASS"
