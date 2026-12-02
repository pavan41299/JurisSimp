import io
import json

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.db import make_engine
from app.ingest import UnreadableDocument, import_judgments, page_at, read_pdf
from app.llm import ModelUnavailable
from app.main import create_app
from app.models import Job, Judgment, Unit
from app.worker import Worker, run_job

TEXT = "The accused shall pay Rs. 500 within two weeks. B. Dadachanji & Co."


class EchoModel:
    name = "echo"

    def __init__(self):
        self.calls, self.fail_on, self.hook = 0, None, None

    def rewrite(self, source, role, context, problems):
        self.calls += 1
        if self.hook:
            self.hook()
        if self.calls == self.fail_on:
            raise ModelUnavailable("down")
        return source.replace("shall", "must")


class Env:
    def __init__(self, path):
        self.engine = make_engine(f"sqlite:///{path.as_posix()}")
        self.model = EchoModel()
        self.app = create_app(self.engine, self.model, start_worker=False)
        self.client = TestClient(self.app)

    def new_job(self, text=TEXT):
        doc = self.client.post("/api/v1/documents/text", json={"text": text}).json()
        job = self.client.post("/api/v1/jobs", json={"document_id": doc["id"]}).json()
        return doc["id"], job["id"]

    def run(self, job_id):
        run_job(self.engine, self.model, job_id)
        return self.client.get(f"/api/v1/jobs/{job_id}").json()


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path / "test.db")
    yield e
    e.client.close()
    e.engine.dispose()


def make_pdf(*pages):
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    for text in pages:
        c.drawString(72, 700, text)
        c.showPage()
    c.save()
    return buffer.getvalue()


def test_full_flow_from_text_to_export(env):
    _, job = env.new_job()
    # Nothing is available before processing finishes.
    assert env.client.get(f"/api/v1/jobs/{job}/result").status_code == 409
    assert env.client.get(f"/api/v1/jobs/{job}/export?format=txt").status_code == 409
    assert env.run(job)["status"] == "DONE"

    # No review is needed: the result and downloads are ready at once.
    result = env.client.get(f"/api/v1/jobs/{job}/result").json()
    assert "must pay Rs. 500" in result["units"][0]["final"]
    assert result["finished_at"] and "attempts" not in result["units"][0]
    flagged = [u for u in result["units"] if u["disposition"] == "NEEDS_REVIEW"]
    assert flagged and all(u["reasons"] for u in flagged)
    for kind, magic in (("txt", b"Pasted text"), ("json", b"{"), ("pdf", b"%PDF"), ("docx", b"PK")):
        r = env.client.get(f"/api/v1/jobs/{job}/export?format={kind}")
        assert r.status_code == 200 and r.content.startswith(magic)
    assert b"Not checked by a person" in env.client.get(
        f"/api/v1/jobs/{job}/export?format=txt").content


def test_review_pages_are_gone(env):
    _, job = env.new_job()
    env.run(job)
    for path in ("/api/v1/reviews", f"/api/v1/reviews/{job}", f"/api/v1/jobs/{job}/draft"):
        assert env.client.get(path).status_code == 404
    assert env.client.post(f"/api/v1/reviews/{job}/release", json={}).status_code in (404, 405)


def test_results_waiting_for_review_become_done(env):
    _, waiting = env.new_job()
    _, released = env.new_job("The court shall hear it. Bail is refused.")
    env.run(waiting), env.run(released)
    with Session(env.engine) as s:
        s.get(Job, waiting).status = "DONE"
        s.get(Job, released).status = "RELEASED"
        s.commit()
    create_app(env.engine, env.model, start_worker=False)
    for job in (waiting, released):
        assert env.client.get(f"/api/v1/jobs/{job}").json()["status"] == "DONE"
        assert env.client.get(f"/api/v1/jobs/{job}/result").status_code == 200


def test_other_workspaces_cannot_see_or_change_anything(env):
    doc, job = env.new_job()
    other = TestClient(env.app)
    assert other.get("/api/v1/documents").json() == []
    assert other.get(f"/api/v1/jobs/{job}").status_code == 404
    assert other.get(f"/api/v1/jobs/{job}/result").status_code == 404
    assert other.post(f"/api/v1/jobs/{job}/cancel").status_code == 404
    assert other.delete(f"/api/v1/documents/{doc}").status_code == 404
    assert other.post("/api/v1/jobs", json={"document_id": doc}).status_code == 404


def test_browsers_check_for_new_pages_and_never_store_private_data(env, tmp_path, monkeypatch):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("first version", encoding="utf-8")
    monkeypatch.setattr("app.main.WEB_FILES", web)
    with TestClient(create_app(env.engine, env.model, start_worker=False)) as client:
        page = client.get("/")
        assert page.text == "first version"
        assert page.headers["cache-control"] == "no-cache"
        (web / "index.html").write_text("a newer, longer version", encoding="utf-8")
        again = client.get("/", headers={"If-None-Match": page.headers["etag"]})
        assert again.status_code == 200 and again.text == "a newer, longer version"
        for path in ("/api/v1/documents", "/api/v1/health"):
            assert client.get(path).headers["cache-control"] == "no-store"


def test_unknown_host_is_refused(env):
    assert env.client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code == 400


def test_failed_job_resumes_without_repeating_work(env):
    _, job = env.new_job()
    env.model.fail_on = 2
    failed = env.run(job)
    assert (failed["status"], failed["finished_units"]) == ("FAILED", 1)
    env.model.fail_on = None
    assert env.client.post(f"/api/v1/jobs/{job}/retry").status_code == 200
    assert env.run(job)["status"] == "DONE"
    assert env.model.calls == 3  # one success, one failure, then one resumed unit
    with Session(env.engine) as s:
        assert [u.ordinal for u in s.get(Job, job).units] == [0, 1]


def test_resume_with_a_different_model_starts_again(env):
    _, job = env.new_job()
    env.model.fail_on = 2
    env.run(job)
    env.client.post(f"/api/v1/jobs/{job}/retry")
    env.model = EchoModel()
    env.model.name = "another-model"
    assert env.run(job)["finished_units"] == 2
    assert env.model.calls == 2


def test_cancel_during_generation_saves_nothing_more(env):
    _, job = env.new_job()
    env.model.hook = lambda: env.client.post(f"/api/v1/jobs/{job}/cancel")
    result = env.run(job)
    assert (result["status"], result["finished_units"]) == ("CANCELLED", 0)
    assert env.model.calls == 1


def test_delete_during_generation_removes_everything(env):
    doc, job = env.new_job()
    env.model.hook = lambda: env.client.delete(f"/api/v1/documents/{doc}")
    run_job(env.engine, env.model, job)
    with Session(env.engine) as s:
        assert s.query(Job).count() == s.query(Unit).count() == 0


def test_worker_recovers_interrupted_jobs(env):
    _, job = env.new_job()
    with Session(env.engine) as s:
        s.get(Job, job).status = "RUNNING"
        s.commit()
    worker = Worker(env.engine, env.model)
    worker._loop = lambda: None
    worker._thread._target = worker._loop
    worker.start()
    worker.stop()
    assert env.client.get(f"/api/v1/jobs/{job}").json()["status"] == "QUEUED"


def test_pdf_pages_are_tracked(env):
    data = make_pdf("The appellant filed this petition.", "We therefore allow the appeal.")
    text, pages = read_pdf(data)
    assert page_at(pages, text.index("We therefore")) == 2
    r = env.client.post("/api/v1/documents/pdf", files={"file": ("case.pdf", data)})
    assert r.status_code == 201 and r.json()["pages"] == 2


@pytest.mark.parametrize("data,message", [
    (b"not a pdf", "not a PDF"),
    (b"%PDF-1.7 damaged", "damaged"),
    (make_pdf("This page has plenty of readable text.", ""), "page(s) [2]"),
])
def test_unreadable_pdfs_are_refused(env, data, message):
    with pytest.raises(UnreadableDocument):
        read_pdf(data)
    r = env.client.post("/api/v1/documents/pdf", files={"file": ("x.pdf", data)})
    # Check the message too, because FastAPI also uses 422 for its own errors.
    assert r.status_code == 422 and message in r.json()["detail"]


def test_library_keeps_judgments_with_the_same_case_id(env, tmp_path):
    row = {"case_id": "1950_1", "title": "A v. B 100%", "date_of_judgement": None,
           "judgement_sent": ["First sentence.", "Second sentence."]}
    path = tmp_path / "data.json"
    path.write_text(json.dumps([row, row]), encoding="utf-8")
    with Session(env.engine) as s:
        assert import_judgments(s, path) == 2
        assert s.query(Judgment).count() == 2
    assert len(env.client.get("/api/v1/library", params={"q": "100%"}).json()) == 2
    assert env.client.get("/api/v1/library", params={"q": "zzz%"}).json() == []
    assert env.client.post("/api/v1/documents/library/1").status_code == 201
