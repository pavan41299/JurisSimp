"""The full summary: the whole judgment in one block."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.llm import InvalidOutput
from app.main import create_app
from app.models import Summary
from app.summary import check_summary, paragraphs_of, story_parts, write_summary
from app.worker import run_story, run_summary
from test_api import Env
from test_story import LONG, StoryModel, story_id

ORDERS = "The appeal is allowed."
WHOLE = "Ram sued Shyam for Rs. 500 in 2010.\nThe trial court ruled for Ram.\n" + ORDERS
GOOD = ("Ram took Shyam to court in 2010, saying Shyam owed him Rs. 500. The trial court "
        "agreed with Ram. Shyam then appealed to a higher court, which looked again at the "
        "case and at what both sides said about the money and the decision.\n\nIn the end, "
        "the appeal was allowed. This means the higher court agreed with the person who "
        "appealed and changed the earlier decision about the money owed by Shyam to Ram.")


def unit(i, source, final=None, role="FACT"):
    return SimpleNamespace(ordinal=i, source=source, final=final or source, role=role)


UNITS = [unit(0, "Ram sued Shyam for Rs. 500 in 2010."),
         unit(1, "The trial court ruled for Ram.", "The first court agreed with Ram."),
         unit(2, ORDERS, role="OPERATIVE")]
CHAPTERS = [{"first": 0, "last": 0, "original": False, "text": "Ram sued Shyam in 2010."},
            {"first": 1, "last": 2, "original": True, "text": "court's words"}]


class SummaryModel:
    name = "fake"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def write_summary(self, data, attempt=1):
        self.seen.append(data)
        reply = self.replies.pop(0) if self.replies else GOOD
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_parts_use_plain_english_where_a_chapter_kept_the_court_words():
    assert story_parts(CHAPTERS, UNITS) == [
        "Ram sued Shyam in 2010.", "The first court agreed with Ram. The appeal is allowed."]


def test_a_good_summary_passes_and_is_split_into_paragraphs():
    model = SummaryModel()
    result = write_summary(model, "Ram v. Shyam", CHAPTERS, UNITS)
    assert result["problems"] == [] and result["attempts"] == 1
    assert len(result["paragraphs"]) == 2 and result["paragraphs"][-1].startswith("In the end")
    assert model.seen[0]["court_orders"] == ORDERS


def test_added_numbers_or_a_missing_result_are_sent_back_to_fix():
    assert any("numbers" in p or "amounts" in p
               for p in check_summary(GOOD.replace("Rs. 500", "Rs. 900"), WHOLE, ORDERS))
    assert any("result" in p for p in check_summary(
        GOOD.replace("the appeal was allowed", "the case ended"), WHOLE, ORDERS))
    model = SummaryModel(GOOD.replace("2010", "2011"), GOOD)
    result = write_summary(model, "Ram v. Shyam", CHAPTERS, UNITS)
    assert result["attempts"] == 2 and result["problems"] == []
    assert model.seen[1]["problems_to_fix"]


def test_a_summary_that_never_passes_is_kept_with_its_problems():
    bad = GOOD.replace("2010", "2011")
    result = write_summary(SummaryModel(bad, bad, bad), "Ram v. Shyam", CHAPTERS, UNITS)
    assert result["problems"] and result["paragraphs"]


def test_no_text_at_all_is_an_error():
    error = InvalidOutput("empty")
    with pytest.raises(InvalidOutput):
        write_summary(SummaryModel(error, error, error), "Ram v. Shyam", CHAPTERS, UNITS)


def test_long_judgments_are_summarised_in_pieces_first(monkeypatch):
    monkeypatch.setattr("app.summary.BATCH_CHARS", 30)
    model = SummaryModel()
    write_summary(model, "Ram v. Shyam", CHAPTERS, UNITS)
    assert [d.get("piece") for d in model.seen] == ["1 of 2", "2 of 2", None]
    assert "court_orders" not in model.seen[0]


class BothModel(StoryModel, SummaryModel):
    def __init__(self):
        StoryModel.__init__(self)
        self.replies_summary, self.seen_summary = [], []

    def write_summary(self, data, attempt=1):
        self.seen_summary.append(data)
        parts = " ".join(data["parts"])
        return (f"{parts} " * 8 + "\n\nIn the end, the court allowed the appeal.").strip()


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path / "summary.db")
    e.client.close()
    e.model = BothModel()
    e.app = create_app(e.engine, e.model, start_worker=False)
    e.client = TestClient(e.app)
    yield e
    e.client.close()
    e.engine.dispose()


def test_summary_is_queued_after_the_story_and_is_private(env):
    _, job = env.new_job(LONG)
    url = f"/api/v1/jobs/{job}/summary"
    assert env.client.get(url).status_code == 409  # not processed yet
    env.run(job)
    first = env.client.get(url).json()
    assert first["status"] == "NONE" and not first["story_ready"]
    assert env.client.post(url).status_code == 409  # the story must be ready first
    run_story(env.engine, env.model, story_id(env, job))
    with Session(env.engine) as s:
        sid = s.query(Summary).filter_by(job_id=job).one().id
    assert env.client.get(url).json()["status"] == "QUEUED"
    run_summary(env.engine, env.model, sid)
    data = env.client.get(url).json()
    assert data["status"] == "READY" and data["paragraphs"]
    assert data["paragraphs"][-1].startswith("In the end")
    assert TestClient(env.app).get(url).status_code == 404


def test_older_judgments_can_ask_for_a_summary(env):
    _, job = env.new_job(LONG)
    env.run(job)
    run_story(env.engine, env.model, story_id(env, job))
    with Session(env.engine) as s:  # as if it was made before summaries existed
        s.query(Summary).delete()
        s.commit()
    url = f"/api/v1/jobs/{job}/summary"
    assert env.client.get(url).json()["status"] == "NONE"
    assert env.client.post(url).json()["status"] == "QUEUED"
    assert env.client.post(url).json()["status"] == "QUEUED"  # not added twice


def test_one_long_block_is_split_into_easy_paragraphs():
    text = ("One. Two. Three. Four. Five. In the end, the appeal was allowed. "
            "That means it won.")
    assert paragraphs_of(text) == ["One. Two. Three.", "Four. Five.",
                                   "In the end, the appeal was allowed. That means it won."]
    assert paragraphs_of("A.\n\nB.") == ["A.", "B."]


def test_full_law_names_and_a_lower_court_are_not_false_alarms():
    whole = "The High Court refused. Offences under Sections 419 and 420 IPC. " + ORDERS
    text = ("A lower court refused. The offences were under Sections 419 and 420 of the Indian "
            "Penal Code. ") * 4 + "In the end, the appeal was allowed."
    assert check_summary(text, whole, ORDERS) == []
