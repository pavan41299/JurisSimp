import csv
import io

import pytest

from app import glossary
from test_api import DECISION, REVIEWER, TOKEN, Env  # noqa: F401


def test_dictionary_entries_are_complete():
    entries = glossary.entries()
    assert len(entries) >= 150
    assert all(e["term"] and len(e["meaning"]) > 10 for e in entries)
    assert len({e["term"].lower() for e in entries}) == len(entries)


def test_longer_terms_win_and_reading_order_is_kept():
    found = [e["term"] for e in glossary.find(
        "The court granted anticipatory bail. Later the impugned order was quashed prima facie.")]
    assert found == ["anticipatory bail", "impugned", "quash", "prima facie"]


def test_short_forms_must_match_case():
    assert [e["term"] for e in glossary.find("An FIR was lodged.")] == ["FIR"]
    assert glossary.find("The fir tree fell.") == []


def test_dictionary_search(env):
    data = env.client.get("/api/v1/dictionary", params={"q": "bail"}).json()
    terms = [t["term"] for t in data["terms"]]
    assert "bail" in terms and "anticipatory bail" in terms and data["version"]


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path / "ratings.db")
    yield e
    e.client.close()
    e.engine.dispose()


def test_results_list_the_legal_words_used(env):
    _, job = env.new_job("The accused shall pay Rs. 500 within two weeks. Bail is refused.")
    env.run(job)
    words = [g["term"] for g in env.client.get(f"/api/v1/jobs/{job}/draft").json()["glossary"]]
    assert words == ["accused", "bail"]


def test_owner_and_reviewer_ratings_are_saved_and_exported(env):
    _, job = env.new_job()
    url = f"/api/v1/jobs/{job}/rating"
    assert env.client.post(url, json={"score": 4}).status_code == 409  # not processed yet
    env.run(job)
    assert env.client.get(url).json()["score"] is None
    assert env.client.post(url, json={"score": 6}).status_code == 422
    assert env.client.post(url, json={"score": 4, "comment": "Clear"}).json()["score"] == 4
    assert env.client.post(url, json={"score": 5}).json()["score"] == 5  # changed, not added
    assert env.client.get(url).json()["score"] == 5

    from fastapi.testclient import TestClient
    assert TestClient(env.app).post(url, json={"score": 1}).status_code == 404

    review = f"/api/v1/reviews/{job}/rating"
    assert env.client.post(review, json={"score": 3, "reviewer": "R"}).status_code == 403
    assert env.client.post(review, headers=REVIEWER,
                           json={"score": 3, "reviewer": "Test Reviewer"}).status_code == 200

    assert env.client.get("/api/v1/ratings.csv").status_code == 403
    rows = list(csv.DictReader(io.StringIO(
        env.client.get("/api/v1/ratings.csv", headers=REVIEWER).text)))
    assert sorted((r["kind"], r["score"], r["rater"]) for r in rows) == [
        ("FAITHFULNESS", "3", "Test Reviewer"), ("UNDERSTANDING", "5", "reader 1")]


def test_statute_page_shows_both_directions_and_state_versions(env):
    from sqlalchemy.orm import Session
    from app.db import Statute, Transition
    with Session(env.engine) as s:
        old = Statute(act="IPC", act_name="IPC", section="420", title="Cheating", source="t")
        new = Statute(act="BNS", act_name="BNS", section="318", title="Cheating", source="t")
        state = Statute(act="IPC", act_name="IPC", section="420", jurisdiction="Kerala",
                        title="Kerala version", source="t")
        s.add_all([old, new, state])
        s.flush()
        s.add(Transition(old_act="IPC", old_ref="420", old_statute_id=old.id, new_act="BNS",
                         new_ref="318(4)", new_statute_id=new.id, subject="Cheating",
                         state="TITLES_MATCH", state_reason="t"))
        s.commit()
    ipc = env.client.get("/api/v1/statutes", params={"act": "IPC", "section": "420"}).json()
    assert ipc["jurisdiction"] == "India" and ipc["new_law"][0]["section"] == "318(4)"
    assert "titles agree" in ipc["new_law"][0]["how"]
    assert [v["jurisdiction"] for v in ipc["state_versions"]] == ["Kerala"]
    bns = env.client.get("/api/v1/statutes", params={"act": "BNS", "section": "318"}).json()
    assert bns["old_law"][0] | {"how": ""} == {"act": "IPC", "section": "420", "subject": "Cheating",
                                              "summary": "", "how": ""}
