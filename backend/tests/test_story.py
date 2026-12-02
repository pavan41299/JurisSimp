from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.llm import InvalidOutput, ModelUnavailable, parse_fact_check, parse_story
from app.main import create_app
from app.models import Job, Story
from app.story import (CHAPTER_CHARS, MAX_CHAPTER_CHARS, check_story, clean_heading,
                       group_parts, write_chapter)
from app.worker import run_story
from test_api import DECISION, REVIEWER, TOKEN, EchoModel, Env

SOURCE = ("The appellant bought the shop from Ram Lal on 04.01.1977 for Rs. 5,000. "
          "He alleged that the tenant had not paid rent for two months. "
          "The High Court dismissed his petition under Section 21 of the Act.")
GOOD = ("The appellant bought the shop from Ram Lal on 4 January 1977 for Rs. 5,000. He claimed "
        "that the tenant had not paid rent for two months. The High Court dismissed his petition "
        "under Section 21 of the Act. This means it refused his request.")


def part(ordinal, source, role="FACT"):
    return SimpleNamespace(ordinal=ordinal, source=source, role=role)


def test_a_faithful_story_passes():
    assert check_story(SOURCE, GOOD, SOURCE, "The petition is dismissed.") == []


@pytest.mark.parametrize("old,new,problem", [
    ("Rs. 5,000", "Rs. 50,000", "amounts"),
    ("4 January 1977", "5 January 1977", "dates"),
    ("two months", "three months", "time periods"),
    ("Section 21", "Section 22", "section numbers"),
    ("Section 21 of the Act", "Section 21 of the Indian Penal Code", "laws"),
    ("The High Court", "The trial court", "courts"),
    ("from Ram Lal", "from his friend Suresh", "names"),
    ("He claimed that the", "The", "claim"),
    ("The High Court dismissed", "The High Court allowed", "results"),
    ("He claimed", "He was angry and claimed", "feelings"),
    ("This means it refused his request.", "He said, “I will never give up.”", "quotation"),
    ("This means it refused his request.", "Here is the simplified version.", "AI"),
])
def test_added_or_changed_details_are_caught(old, new, problem):
    assert old in GOOD
    found = check_story(SOURCE, GOOD.replace(old, new), SOURCE)
    assert any(problem in p for p in found), found


# From a real qwen3:4b trial on Union of India v. Association of Unified Telecom
# Service Providers (23 July 2021). Both passed under story-1.
AGR = ("There was no scope for raising any further dispute with respect to AGR dues. "
       "A new round of litigation is prohibited.")


@pytest.mark.parametrize("story,word", [
    ("The court said no new disputes could be made about these taxes.", "tax"),
    ("The telecom companies could not avoid paying fines for errors.", "fines"),
])
def test_a_wrong_subject_or_consequence_is_caught(story, word):
    # A penalty elsewhere in the judgment does not support one in this chapter.
    whole = AGR + " Default makes penalty and interest payable by the telecom companies."
    assert any(f"'{word}" in p for p in check_story(AGR, story, whole))
    assert check_story(AGR, "The court said no new disputes could be raised about AGR dues.",
                       whole) == []


def test_similar_words_for_the_same_subject_are_fine():
    source = "The lessee did not vacate the shop after the lessor sent notice."
    assert check_story(source, "The tenant did not leave the shop after the landlord "
                               "sent notice.", source) == []


def test_headings_use_normal_capitals_and_supported_words():
    assert clean_heading("The Shop And The Rent", SOURCE, GOOD, SOURCE) == "The shop and the rent"
    assert clean_heading("Why Ram Lal Sold the Shop", SOURCE, GOOD, SOURCE) is None
    assert clean_heading("Ram Lal and the Shop", SOURCE, GOOD, SOURCE) == "Ram Lal and the shop"
    assert clean_heading("x" * 100, SOURCE, GOOD, SOURCE) is None


def test_page_marks_are_not_sent_to_the_model():
    model = StoryModel(("How it began", GOOD))
    write_chapter(model, "A v. B", [part(0, SOURCE + " 12 | P a g e")], SOURCE, "1 of 1")
    assert "P a g e" not in model.seen[0]["source_text"] and model.seen[0]["chapter"] == "1 of 1"


def test_this_courts_result_cannot_be_left_out():
    found = check_story("We heard both sides. The appeal is allowed.",
                        "The court listened to both sides.", "", "The appeal is allowed.")
    assert any("Left out" in p for p in found)


def test_a_claim_cannot_become_fact():
    found = check_story("The tenant alleged that the notice was forged.",
                        "The notice was forged.", "")
    assert any("claim" in p for p in found)


def test_every_part_is_in_exactly_one_chapter():
    units = [part(i, "x" * size) for i, size in enumerate([900] * 10 + [CHAPTER_CHARS + 500, 10])]
    groups = group_parts(units)
    assert [u.ordinal for g in groups for u in g] == list(range(12))
    assert all(len(g) == 1 or sum(len(u.source) for u in g) <= CHAPTER_CHARS for g in groups)


class StoryModel(EchoModel):
    """Returns the given replies, then repeats the source, which always passes."""

    def __init__(self, *replies):
        super().__init__()
        self.replies, self.seen, self.story_hook = list(replies), [], None
        self.fact_replies, self.fact_checks = [], []

    def tell_story(self, data, attempt=1):
        self.seen.append(data)
        if self.story_hook:
            self.story_hook()
        reply = self.replies.pop(0) if self.replies else ("What happened", data["source_text"])
        if isinstance(reply, Exception):
            raise reply
        return reply


    def find_unsupported(self, source, sentences):
        self.fact_checks.append(sentences)
        reply = self.fact_replies.pop(0) if self.fact_replies else []
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_the_ai_fact_check_can_reject_a_chapter():
    model = StoryModel(("Start", GOOD), ("The shop", GOOD))
    model.fact_replies = [[(1, "The source says he bought it, not sold it.")], []]
    chapter = write_chapter(model, "A v. B", [part(0, SOURCE)], SOURCE, "")
    assert not chapter["original"] and chapter["attempts"] == 2
    assert model.fact_checks[0][0].startswith("The appellant bought the shop")
    assert "not sold it" in model.seen[1]["problems_to_fix"][0]


def test_rules_run_before_the_ai_fact_check():
    model = StoryModel(("Start", GOOD.replace("5,000", "50,000")), ("The shop", GOOD))
    write_chapter(model, "A v. B", [part(0, SOURCE)], SOURCE, "")
    assert len(model.fact_checks) == 1  # only the chapter that passed the rules


def test_original_text_is_used_when_the_fact_check_never_passes():
    model = StoryModel()
    model.fact_replies = [[(1, "Swapped people.")], InvalidOutput("no answer"), [(2, "Added a date.")]]
    chapter = write_chapter(model, "A v. B", [part(0, SOURCE)], SOURCE, "")
    assert chapter["original"] and chapter["text"] == SOURCE and chapter["attempts"] == 3


@pytest.mark.parametrize("content", [
    "not json", '{"results": []}',
    '{"results": [{"number": 1, "reason": "x", "supported": true}]}',
    '{"results": [{"number": 1, "reason": "x", "supported": "yes"}, '
    '{"number": 2, "reason": "y", "supported": true}]}',
    '{"results": [{"number": 1, "reason": "x", "supported": true}, '
    '{"number": 1, "reason": "y", "supported": true}]}',
])
def test_an_incomplete_fact_check_is_not_trusted(content):
    with pytest.raises(InvalidOutput):
        parse_fact_check(content, 2)


def test_a_complete_fact_check_is_read():
    content = ('{"results": [{"number": 1, "reason": "ok", "supported": true}, '
               '{"number": 2, "reason": "Wrong court.", "supported": false}]}')
    assert parse_fact_check(content, 2) == [(2, "Wrong court.")]


def test_a_rejected_chapter_is_retried_with_the_reason():
    model = StoryModel(("Start", GOOD.replace("5,000", "50,000")), ("The shop", GOOD))
    chapter = write_chapter(model, "A v. B", [part(0, SOURCE)], SOURCE, "")
    assert chapter["text"] == GOOD and not chapter["original"]
    assert chapter["title"] == "The shop" and chapter["attempts"] == 2
    assert any("amounts" in p for p in model.seen[1]["problems_to_fix"])


def test_original_text_is_used_when_no_attempt_is_safe():
    bad = ("Start", GOOD.replace("5,000", "50,000"))
    model = StoryModel(bad, InvalidOutput("bad reply"), bad)
    chapter = write_chapter(model, "A v. B", [part(0, SOURCE)], SOURCE, "")
    assert chapter["original"] and chapter["text"] == SOURCE and chapter["problems"]


def test_a_bad_heading_is_left_out():
    chapter = write_chapter(StoryModel(("The secret of Suresh", GOOD)), "A v. B",
                            [part(0, SOURCE)], SOURCE, "")
    assert chapter["text"] == GOOD and chapter["title"] is None


def test_very_long_text_is_never_sent():
    model = StoryModel()
    chapter = write_chapter(model, "A v. B", [part(0, "word " * MAX_CHAPTER_CHARS)], "", "")
    assert chapter["original"] and model.seen == []


@pytest.mark.parametrize("content", [
    "not json", "[]", '{"story": "x"}', '{"title": "x", "story": " "}',
    '{"title": 1, "story": "x"}', '{"title": "x", "story": "y", "extra": "z"}'])
def test_unusable_story_replies_are_rejected(content):
    with pytest.raises(InvalidOutput):
        parse_story(content)


# Two sentences that are too long to share a chapter.
LONG = ("The appellant filed this petition " + "in the court " * 130 + "in 1969. "
        "We allow the appeal " + "for these reasons " * 90 + "today.")


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path / "story.db")
    e.client.close()
    e.model = StoryModel()
    e.app = create_app(e.engine, e.model, TOKEN, start_worker=False)
    e.client = TestClient(e.app)
    yield e
    e.client.close()
    e.engine.dispose()


def story_id(env, job):
    with Session(env.engine) as s:
        return s.query(Story).filter_by(job_id=job).one().id


def test_story_is_created_automatically_and_is_private(env):
    _, job = env.new_job(LONG)
    url = f"/api/v1/jobs/{job}/story"
    assert env.client.get(url).status_code == 409
    env.run(job)
    waiting = env.client.get(url).json()
    assert waiting["status"] == "QUEUED" and waiting["chapters"] == []

    run_story(env.engine, env.model, story_id(env, job))
    data = env.client.get(url).json()
    assert (data["status"], data["done"], data["total"]) == ("READY", 2, 2)
    assert [(c["first"], c["last"]) for c in data["chapters"]] == [(0, 0), (1, 1)]
    assert all(c["source"] for c in data["chapters"])
    assert [o["ordinal"] for o in data["orders"]] == [1]
    assert "attempts" not in data["chapters"][0]

    other = TestClient(env.app)
    assert other.get(url).status_code == other.post(url).status_code == 404
    # A story must not make the result or its downloads available.
    assert env.client.get(f"/api/v1/jobs/{job}/result").status_code == 409
    assert env.client.get(f"/api/v1/jobs/{job}/export?format=txt").status_code == 409


def test_older_jobs_can_get_a_story(env):
    _, job = env.new_job()
    env.run(job)
    with Session(env.engine) as s:
        s.query(Story).delete()
        s.commit()
    url = f"/api/v1/jobs/{job}/story"
    assert env.client.get(url).json()["status"] == "NONE"
    assert env.client.post(url).json()["status"] == "QUEUED"
    assert env.client.post(url).json()["status"] == "QUEUED"  # asking twice is safe
    with Session(env.engine) as s:
        assert s.query(Story).count() == 1


def test_failed_story_continues_and_hides_unfinished_text(env):
    _, job = env.new_job(LONG)
    env.run(job)
    url, sid = f"/api/v1/jobs/{job}/story", story_id(env, job)
    env.model.replies = [("Start", LONG.split(" We allow")[0]), ModelUnavailable("down")]
    run_story(env.engine, env.model, sid)
    failed = env.client.get(url).json()
    assert (failed["status"], failed["done"], failed["chapters"]) == ("FAILED", 1, [])
    assert "Ollama" in failed["error"]
    assert env.client.post(url).json()["status"] == "QUEUED"
    run_story(env.engine, env.model, sid)
    assert env.client.get(url).json()["status"] == "READY"
    assert len(env.model.seen) == 3  # the finished chapter was not written again


def test_story_made_with_older_rules_can_be_replaced(env):
    _, job = env.new_job()
    env.run(job)
    url, sid = f"/api/v1/jobs/{job}/story", story_id(env, job)
    run_story(env.engine, env.model, sid)
    assert env.client.get(url).json()["outdated"] is False
    assert env.client.post(url).json()["status"] == "READY"  # nothing to do
    with Session(env.engine) as s:
        s.get(Story, sid).manifest = {"story": "old"}
        s.commit()
    assert env.client.get(url).json()["outdated"] is True
    assert env.client.post(url).json()["status"] == "QUEUED"
    run_story(env.engine, env.model, sid)
    data = env.client.get(url).json()
    assert data["outdated"] is False and data["done"] == data["total"]


def test_new_judgments_go_before_unfinished_stories(env):
    _, job = env.new_job()
    env.run(job)
    sid = story_id(env, job)
    _, waiting = env.new_job()
    run_story(env.engine, env.model, sid)
    assert env.client.get(f"/api/v1/jobs/{job}/story").json()["status"] == "QUEUED"
    assert env.model.seen == []
    env.run(waiting)
    run_story(env.engine, env.model, sid)
    assert env.client.get(f"/api/v1/jobs/{job}/story").json()["status"] == "READY"


def test_deleting_the_document_while_writing_removes_the_story(env):
    doc, job = env.new_job()
    env.run(job)
    sid = story_id(env, job)
    env.model.story_hook = lambda: env.client.delete(f"/api/v1/documents/{doc}")
    run_story(env.engine, env.model, sid)
    with Session(env.engine) as s:
        assert s.query(Job).count() == s.query(Story).count() == 0


def test_release_does_not_change_or_export_the_story(env):
    _, job = env.new_job()
    env.run(job)
    run_story(env.engine, env.model, story_id(env, job))
    url, review = f"/api/v1/jobs/{job}/story", f"/api/v1/reviews/{job}"
    before = env.client.get(url).json()
    for u in env.client.get(review, headers=REVIEWER).json()["units"]:
        env.client.post(f"{review}/units/{u['ordinal']}", headers=REVIEWER,
                        json=DECISION | {"action": "KEEP_ORIGINAL"}).raise_for_status()
    env.client.post(f"{review}/release", headers=REVIEWER, json={
        "reviewer": "Test Reviewer", "confirm_full_review": True}).raise_for_status()
    assert env.client.get(url).json() == before
    exported = env.client.get(f"/api/v1/jobs/{job}/export?format=json").json()
    assert not {"story", "chapters"} & set(exported)
