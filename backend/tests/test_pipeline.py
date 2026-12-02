import pytest
from sqlalchemy.orm import Session

from app.db import make_engine
from app.kb import is_amendment_fragment
from app.llm import InvalidOutput, ModelUnavailable, parse_reply
from app.pipeline import MAX_UNIT_CHARS, fkgl, simplify_text, simplify_unit

SOURCE = "The accused shall pay Rs. 500 within two weeks."
GOOD = "The accused must pay Rs. 500 within two weeks."
BAD = "The accused may pay Rs. 500 within two weeks."


class FakeModel:
    name = "fake"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.problems_seen = []

    def rewrite(self, source, role, context, problems):
        self.problems_seen.append(list(problems))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def session():
    with Session(make_engine("sqlite://")) as s:
        yield s


def test_good_rewrite_is_used(session):
    result = simplify_unit(session, FakeModel(GOOD), SOURCE)
    assert (result.final, result.disposition) == (GOOD, "MACHINE_PASSED")


def test_retry_tells_the_model_what_was_wrong(session):
    model = FakeModel(BAD, GOOD)
    result = simplify_unit(session, model, SOURCE)
    assert result.final == GOOD and len(result.attempts) == 2
    assert any("DEONTIC" in p for p in model.problems_seen[1])


@pytest.mark.parametrize("replies", [
    (BAD, BAD), (None,), (InvalidOutput("bad"), InvalidOutput("bad"))])
def test_original_is_kept_when_no_rewrite_is_safe(session, replies):
    result = simplify_unit(session, FakeModel(*replies), SOURCE)
    assert (result.final, result.disposition) == (SOURCE, "ORIGINAL_RETAINED")
    assert result.reasons


def test_model_outage_is_not_reported_as_a_result(session):
    with pytest.raises(ModelUnavailable):
        simplify_unit(session, FakeModel(ModelUnavailable("down")), SOURCE)


def test_long_unit_never_reaches_the_model(session):
    source = "word " * MAX_UNIT_CHARS
    model = FakeModel()
    result = simplify_unit(session, model, source)
    assert result.final == source and model.problems_seen == []


def test_unmatched_citation_needs_review(session):
    text = "The charge was under Section 420 of the Code."
    result = simplify_unit(session, FakeModel(text), text)
    assert result.disposition == "NEEDS_REVIEW"
    assert result.unresolved_citations == ["S:420"]


def test_units_keep_their_order_and_source_positions(session):
    text = f"{SOURCE} We allow the appeal."
    results = simplify_text(session, FakeModel(GOOD, "We allow the appeal."), text)
    assert [r.ordinal for r in results] == [0, 1]
    assert all(text[r.start:r.end] == r.source for r in results)


@pytest.mark.parametrize("content", [
    "not json", "[]", '{"simplified_text": "x"}',
    '{"simplified_text": " ", "unable_to_simplify": false}',
    '{"simplified_text": "x", "unable_to_simplify": false, "extra": 1}',
])
def test_unusable_replies_are_rejected(content):
    with pytest.raises(InvalidOutput):
        parse_reply(content)


def test_section_text_and_word_meanings_reach_the_model(session):
    from app.db import Statute
    session.add(Statute(act="IPC", act_name="Indian Penal Code", section="420",
                        title="Cheating", text="Whoever cheats shall be punished.", source="t"))
    session.commit()
    model = FakeModel("The accused was charged under Section 420 of the Indian Penal Code.")
    model.contexts = []
    original = model.rewrite
    model.rewrite = lambda s, r, c, p: (model.contexts.append(c), original(s, r, c, p))[1]
    simplify_unit(session, model,
                  "The accused was charged under Section 420 of the Indian Penal Code.")
    context = model.contexts[0]
    assert context[0]["text"] == "Whoever cheats shall be punished."
    assert {"term": "accused"} .items() <= context[-1]["plain_meanings_of_legal_words"][0].items()


def test_readability_score():
    assert fkgl("") is None
    assert fkgl("The cat sat.") < fkgl("Constitutional interpretation necessitates deliberation.")


def test_state_amendments_are_detected():
    assert is_amendment_fragment("or Schedule of the Act.(1) For the existing sub-section")
    assert is_amendment_fragment("of the Code of Civil Procedure, 1908, in its application to")
    assert not is_amendment_fragment("Compensatory costs in respect of false claims")
