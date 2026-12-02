import csv
import io

import pytest

from app import glossary
from test_api import Env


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
    words = [g["term"] for g in env.client.get(f"/api/v1/jobs/{job}/result").json()["glossary"]]
    assert words == ["accused", "bail"]


def test_reader_ratings_are_saved_and_exported(env):
    _, job = env.new_job()
    url = f"/api/v1/jobs/{job}/rating"
    assert env.client.post(url, json={"score": 4}).status_code == 409  # not processed yet
    env.run(job)
    assert env.client.get(url).json()["UNDERSTANDING"]["score"] is None
    assert env.client.post(url, json={"score": 6}).status_code == 422
    assert env.client.post(url, json={"score": 4, "comment": "Clear"}).json()["score"] == 4
    assert env.client.post(url, json={"score": 5}).json()["score"] == 5  # changed, not added
    assert env.client.post(url, json={"kind": "FAITHFULNESS", "score": 3}).status_code == 200
    assert env.client.post(url, json={"kind": "OTHER", "score": 3}).status_code == 422
    mine = env.client.get(url).json()
    assert (mine["UNDERSTANDING"]["score"], mine["FAITHFULNESS"]["score"]) == (5, 3)

    from fastapi.testclient import TestClient
    assert TestClient(env.app).post(url, json={"score": 1}).status_code == 404

    rows = list(csv.DictReader(io.StringIO(env.client.get("/api/v1/ratings.csv").text)))
    assert sorted((r["kind"], r["score"], r["rater"]) for r in rows) == [
        ("FAITHFULNESS", "3", "reader 1"), ("UNDERSTANDING", "5", "reader 1")]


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


def test_acts_list_and_their_sections_in_number_order(env):
    from sqlalchemy.orm import Session
    from app.acts import ACTS
    from app.db import Statute
    with Session(env.engine) as s:
        s.add_all([Statute(act="IPC", act_name="Indian Penal Code", section=n, title=f"T{n}",
                           source="t") for n in ("10", "2", "2A", "100")]
                  + [Statute(act="CPC", act_name="CPC", section="9A", jurisdiction="Maharashtra",
                             title="State only", source="t"),
                     Statute(act="BNS", act_name="BNS", section="1", title="Short title",
                             source="t")])
        s.commit()
    acts = env.client.get("/api/v1/acts").json()
    assert [a["act"] for a in acts] == ["IPC", "CPC", "BNS"]  # 1860, 1908, 2023
    assert [a["year"] for a in acts] == [1860, 1908, 2023]
    ipc = acts[0]
    assert ipc["sections"] == 4 and ipc["about"] == ACTS["IPC"]["about"]
    sections = env.client.get("/api/v1/acts/IPC/sections").json()
    assert [x["section"] for x in sections] == ["2", "2A", "10", "100"]
    assert env.client.get("/api/v1/acts/CPC/sections").json() == [
        {"section": "9A", "title": "State only", "state_only": "Maharashtra"}]
    assert env.client.get("/api/v1/acts/NOPE/sections").status_code == 404


def test_every_act_in_the_data_has_a_description():
    import csv
    from pathlib import Path
    from app.acts import ACTS
    extra = Path(__file__).parents[1] / "resources" / "extra_statutes.csv"
    with extra.open(encoding="utf-8") as f:
        assert {row["act"] for row in csv.DictReader(f)} <= set(ACTS)
    assert all(len(info["about"]) > 60 for info in ACTS.values())
