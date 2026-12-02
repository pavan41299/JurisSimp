import pytest
from sqlalchemy.orm import Session

from app.db import Statute, Transition, make_engine
import csv

from app.kb import MAPPINGS_FILE, _tidy_ref, old_sections, public_transitions, resolve
from app.nlp import classify, split_sentences


def test_abbreviations_and_initials_do_not_split_sentences():
    text = ("Mr. A.V. Sastri appeared for the appellant. The accused paid Rs. 500 "
            "under S. 420. The appeal is dismissed.")
    assert [s.text for s in split_sentences(text)] == [
        "Mr. A.V. Sastri appeared for the appellant.",
        "The accused paid Rs. 500 under S. 420.",
        "The appeal is dismissed.",
    ]


def test_offsets_cover_all_source_text():
    text = "  First point.\n\n12. Second point?  Third (final) point.\n"
    sentences = split_sentences(text)
    assert all(text[s.start:s.end] == s.text for s in sentences)
    covered = "".join(s.text for s in sentences)
    assert "".join(covered.split()) == "".join(text.split())


@pytest.mark.parametrize("text,role", [
    ("The appeal fails and the appeal is dismissed with costs.", "OPERATIVE"),
    ("We allow the appeal.", "OPERATIVE"),
    ("The accused shall not leave the country.", "DEONTIC"),
    ("The charge was under Section 420 of the Indian Penal Code.", "STATUTORY"),
    ("The question is whether the suit was barred.", "ISSUE"),
    ("In our opinion the evidence was unreliable.", "REASONING"),
    ("The appellant filed the petition in 1969.", "FACT"),
])
def test_roles(text, role):
    assert classify(text).name == role


def test_another_courts_order_is_not_operative():
    role = classify("The High Court held that the petition is dismissed.")
    assert role.name != "OPERATIVE" and role.needs_review


def test_mixed_orders_need_review():
    role = classify("The trial court had dismissed the application. We allow the appeal.")
    assert role.name == "OPERATIVE" and role.needs_review


def test_text_without_cues_needs_review():
    role = classify("B. Dadachanji & Co.")
    assert role.name == "FACT" and role.needs_review


@pytest.fixture
def session():
    with Session(make_engine("sqlite://")) as s:
        s.add_all([
            Statute(act="IPC", act_name="IPC", section="420", title="Cheating", source="test"),
            Statute(act="CrPC", act_name="CrPC", section="161", title="Police", source="test"),
        ])
        s.commit()
        yield s


def test_section_resolves_when_one_act_is_named(session):
    matched, unresolved = resolve(session, "Section 420 of the Indian Penal Code")
    assert [(s.act, s.section) for s in matched] == [("IPC", "420")] and unresolved == []


@pytest.mark.parametrize("text", [
    "Section 420 of the Code",
    "Section 420 of the Indian Penal Code and the Evidence Act",
])
def test_unclear_act_is_never_guessed(session, text):
    assert resolve(session, text) == ([], ["S:420"])


@pytest.mark.parametrize("state", ["TITLES_MATCH", "FROM_TABLE"])
def test_every_mapping_is_shown(session, state):
    statute = session.query(Statute).filter_by(act="CrPC").one()
    session.add(Transition(old_act="CrPC", old_ref="161", old_statute_id=statute.id,
                           new_act="BNSS", new_ref="180", state=state, state_reason="test"))
    session.commit()
    assert [t.new_ref for t in public_transitions(session, statute)] == ["180"]


def test_a_state_amendment_is_never_used_for_a_citation(session):
    session.add(Statute(act="IPC", act_name="IPC", section="421", jurisdiction="Maharashtra",
                        title="State version", source="test"))
    session.commit()
    assert resolve(session, "Section 421 of the Indian Penal Code") == ([], ["S:421"])


@pytest.mark.parametrize("ref,sections", [
    ("420", ["420"]),
    ("376(1) & 376(2)", ["376"]),
    ("29 and 29A", ["29", "29A"]),
    ("23 Clause-1", ["23"]),
    ("3, para 1", ["3"]),
    ("171-I", ["171I"]),
    ("232, 246 to 249, 255, 489A", ["246", "247", "248", "249", "232", "255", "489A"]),
    ("(1)/(2) 228A (3)", ["228A"]),
    ("498A Explanat ion", ["498A"]),
    ("New", []), ("-", []),
    ("In the IPC, definitions are not consolidated in one section but spread across", []),
])
def test_old_sections_are_read_from_table_references(ref, sections):
    assert old_sections(ref) == sections


# Pairs that the earlier spreadsheet lost or put on the wrong row.
@pytest.mark.parametrize("old,new", [
    ("IPC 302", "BNS 103(1)"), ("IPC 420", "BNS 318(4)"), ("IPC 376D", "BNS 70(1)"),
    ("IPC 354", "BNS 74"), ("IPC 354A", "BNS 75"), ("IPC 34", "BNS 3(5)"),
    ("IPC 120B", "BNS 61(2)"), ("IPC 307", "BNS 109"), ("IPC 304B", "BNS 80"),
    ("CrPC 438", "BNSS 482"), ("CrPC 154", "BNSS 173"), ("CrPC 482", "BNSS 528"),
    ("IEA 65B", "BSA 63"),
])
def test_known_pairs_are_in_the_mapping_table(old, new):
    old_act, old_section = old.split()
    new_act, new_section = new.split()
    with MAPPINGS_FILE.open(encoding="utf-8") as f:
        pairs = {(r["old_act"], s, r["new_act"], _tidy_ref(r["new_ref"]))
                 for r in csv.DictReader(f) for s in old_sections(r["old_ref"])}
    assert (old_act, old_section, new_act, new_section) in pairs


def test_every_mapping_row_has_both_sides():
    with MAPPINGS_FILE.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) > 1200
    assert all(r["new_ref"] for r in rows)
    blank = [r for r in rows if not r["old_ref"]]
    assert blank == []  # the old spreadsheet had 452 IPC rows like this
