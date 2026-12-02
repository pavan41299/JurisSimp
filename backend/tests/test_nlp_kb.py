import pytest
from sqlalchemy.orm import Session

from app.db import Statute, Transition, make_engine
from app.kb import public_transitions, resolve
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


@pytest.mark.parametrize("state,visible", [
    ("BLOCKED", 0), ("NEEDS_REVIEW", 0), ("TITLE_MATCHED", 0), ("REVIEWED", 1)])
def test_only_reviewed_mappings_are_public(session, state, visible):
    statute = session.query(Statute).filter_by(act="CrPC").one()
    session.add(Transition(old_act="CrPC", old_ref="161", old_statute_id=statute.id,
                           new_act="BNSS", new_ref="180", state=state, state_reason="test"))
    session.commit()
    assert len(public_transitions(session, statute)) == visible
