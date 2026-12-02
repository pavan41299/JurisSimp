import csv

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import make_engine
from app.extract import citations
from app.ingest import UnreadableDocument, check_text, read_pdf, unwrap_pdf
from app.lexicon import use_for
from app.main import create_app
from app.models import PdfJudgment
from app.nlp import classify, split_sentences
from app.pdf_library import index_pdfs
from app.verify import verify
from test_api import EchoModel, make_pdf


@pytest.mark.parametrize("role,strength,subtype,phrase,expected", [
    ("OPERATIVE", "High", "Core seed inventory", "allowed", "UNUSED"),
    ("DEONTIC", "High", "Core seed inventory", "may", "UNUSED"),
    ("DEONTIC", "High", "Conditional / exception / time", "provided that", "UNUSED"),
    ("STATUTORY", "High", "Citation syntax", "act of parliament", "UNUSED"),
    ("REASONING", "High", "Core seed inventory", "held", "HINT"),
    ("FACT", "Low", "Evidence / chronology", "brief facts", "HINT"),
    ("ISSUE", "High", "Issue framing", "falls for determination", "STRONG"),
])
def test_how_far_each_cue_is_trusted(role, strength, subtype, phrase, expected):
    assert use_for(role, strength, subtype, phrase) == expected


# The first two are from the judgment library. Importing every "High" cue
# marked both as court orders.
@pytest.mark.parametrize("text", [
    "The trees are sold and allowed to be felled by leaving the roots intact.",
    "If that question was answered in the affirmative, the suit would have to be dismissed.",
    "The respondent asked that the petition be dismissed.",
    "Counsel prayed that the appeal be allowed.",
])
def test_possible_or_requested_orders_are_not_operative(text):
    assert classify(text).name != "OPERATIVE"


@pytest.mark.parametrize("text", [
    "The Court must decide whether the appellant has standing.",
    "We must examine whether the notice was valid.",
])
def test_the_courts_own_task_is_an_issue(text):
    assert classify(text).name == "ISSUE"


def test_changed_order_and_rule_references_are_rejected():
    source = "The Court referred to Order XXXIX Rule 1 of the CPC."
    assert citations(source) == {"Order:XXXIX Rule 1"}
    assert classify(source).name == "STATUTORY"
    assert citations("Order 39, Rules 1 and 2") == {"Order:39 Rule 1", "Order:39 Rule 2"}
    report = verify(source, source.replace("Rule 1", "Rule 2"))
    assert report.verdict == "REJECT"
    assert "STATUTE" in {f.check for f in report.findings}


# The next four come from a real run on Chintaman v. State of Maharashtra
# (7 August 1996), read from a JUDIS PDF.
def test_exhibit_abbreviation_does_not_split_a_sentence():
    text = ("Counsel stated that the High Court was in error in not relying upon the sale "
            "deed (Exts. 39 and 40) to an extent of Rs.5,000/- per sq. ft. The appeal fails.")
    assert len(split_sentences(text)) == 2


def test_modifying_an_award_is_an_order_and_must_stay_one():
    source = "The award and decree of the reference Court is modified to the above extent."
    assert classify(source).name == "OPERATIVE"
    report = verify(source, "The reference court changed its decision to match the above description.")
    assert report.verdict == "REJECT"
    assert "OPERATIVE" in {f.check for f in report.findings}


def test_named_court_cannot_become_just_the_court():
    report = verify("The reference Court had committed manifest error of law in relying on that evidence.",
                    "The court made a big mistake in law by using that evidence.")
    assert report.verdict == "REJECT"
    assert "COURT" in {f.check for f in report.findings}
    assert verify("The High Court dismissed the suit.", "The High Court rejected the suit.").verdict != "REJECT"


def test_affirming_a_lower_courts_order_is_operative():
    role = classify("The appeal is dismissed, and the order of the trial court is affirmed.")
    assert role.name == "OPERATIVE"


def test_ordinary_orders_are_not_citations():
    assert citations("The order of 12 May 1959 was set aside.") == set()


def test_only_english_text_is_accepted():
    with pytest.raises(UnreadableDocument, match="English"):
        check_text("यह निर्णय हिंदी में लिखा गया है।")
    check_text("The appellant, श्री Ram, filed this appeal in the High Court.")


def test_only_an_exact_length_prefix_is_removed():
    pdf = make_pdf("The appellant filed this petition.")
    wrapped = len(pdf).to_bytes(4, "little") + pdf
    assert unwrap_pdf(wrapped) == pdf and unwrap_pdf(pdf) == pdf
    assert read_pdf(wrapped) == read_pdf(pdf)
    for bad in ((len(pdf) + 1).to_bytes(4, "little") + pdf, b"<html>" + pdf):
        with pytest.raises(UnreadableDocument, match="not a PDF"):
            read_pdf(bad)


def test_judis_header_is_removed_only_from_the_top_of_a_page():
    header = "http://JUDIS.NIC.IN SUPREME COURT OF INDIA Page 2 of 2 "
    text, pages = read_pdf(make_pdf("The appeal was heard and is", header + "dismissed with costs."))
    assert text == "The appeal was heard and is\ndismissed with costs."
    assert text[pages[1]["start"]:pages[1]["end"]] == "dismissed with costs."

    quoted = "The report was found at " + header.strip()
    assert read_pdf(make_pdf(quoted))[0] == quoted

    # A page with only a header has no judgment text, so the file is refused.
    with pytest.raises(UnreadableDocument, match="page"):
        read_pdf(make_pdf("This page has plenty of readable text.", header))


def test_pdf_library(tmp_path):
    folder = tmp_path / "pdfs"
    folder.mkdir()
    rows = [("1-2001", "", "good"), ("2-2001", "", "empty"), ("3-2001", "HIN", "hindi"),
            ("4-2001", "", "missing"), ("1-2001", "", "good")]
    fields = ["diary_no", "case_no", "pet", "res", "judgment_dates", "temp_link", "language"]
    with (tmp_path / "j.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        for diary, language, name in rows:
            writer.writerow([diary, "C.A. 99", "RAM", "STATE", "01-02-2001",
                             f"jonew/judis/{name}.pdf", language])
    pdf = make_pdf("The appellant filed this petition.", "We therefore allow the appeal.")
    (folder / "1-2001___jonew__judis__good.pdf").write_bytes(pdf)
    (folder / "2-2001___jonew__judis__empty.pdf").write_bytes(b"")
    (folder / "3-2001___jonew__judis__hindi.pdf").write_bytes(pdf)
    (folder / "unlisted.pdf").write_bytes(pdf)

    engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    with Session(engine) as s:
        counts = index_pdfs(s, tmp_path / "j.csv", folder)
        assert counts == {"indexed": 1, "empty file": 1, "marked as another language": 1,
                          "CSV row without a matching file": 1, "repeated CSV row": 1,
                          "file without a CSV row": 1}
        pdf_id = s.query(PdfJudgment).one().id

    with TestClient(create_app(engine, EchoModel(), "token", start_worker=False)) as client:
        for q in ("ram state", "C.A. 99", "2001"):
            found = client.get("/api/v1/library", params={"source": "pdf", "q": q}).json()
            assert [r["title"] for r in found] == ["RAM v. STATE"]
        added = client.post(f"/api/v1/documents/pdf-library/{pdf_id}")
        assert added.status_code == 201 and added.json()["pages"] == 2
        (folder / "1-2001___jonew__judis__good.pdf").unlink()
        assert client.post(f"/api/v1/documents/pdf-library/{pdf_id}").status_code == 404
    engine.dispose()
