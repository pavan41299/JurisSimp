"""Check the review screens using a copy of a job that is waiting for review.

Usage: ..\\backend\\.venv\\Scripts\\python.exe review_check.py

Runs a second copy of the app on port 8010, so the real app can stay open.
Every change is made to a temporary copy of the database, which is deleted.
"""
import hashlib, os, secrets, socket, sqlite3, subprocess, sys, time
from pathlib import Path

import httpx

sys.stdout.reconfigure(encoding="utf-8")
PORT = 8010
here = Path(__file__).resolve().parent
backend = here.parent / "backend"
real = Path(os.environ["LOCALAPPDATA"]) / "JurisSimplify" / "jurissimplify.db"
out = here / "output" / time.strftime("review-%Y%m%d-%H%M%S")
out.mkdir(parents=True)
copy = out / "copy.db"


def snapshot():
    db = sqlite3.connect(f"file:{real.as_posix()}?mode=ro", uri=True)
    try:
        return (db.execute("select id, status, reviewer from jobs order by id").fetchall(),
                db.execute("select count(*) from units where decision is not null").fetchone())
    finally:
        db.close()


with socket.socket() as probe:
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        probe.bind(("127.0.0.1", PORT))
    except OSError as error:
        raise SystemExit(f"Port {PORT} is in use ({error}).")

before, code, proc = snapshot(), 1, None
try:
    src = sqlite3.connect(f"file:{real.as_posix()}?mode=ro", uri=True)
    db = sqlite3.connect(copy)
    src.backup(db)
    src.close()
    row = db.execute("""select j.id, d.id, d.title, j.total_units from jobs j
                        join documents d on d.id = j.document_id
                        where j.status = 'REVIEW_REQUIRED' order by j.created_at desc""").fetchone()
    if row is None:
        db.close()
        raise SystemExit("No job is waiting for review, so there is nothing to check.")
    job, document, title, total = row
    cookie, token = secrets.token_urlsafe(32), secrets.token_urlsafe(18)
    # In the copy only: give the test browser this document, clear any
    # decisions, and cancel unfinished jobs so the copy does not run them.
    db.execute("update documents set owner=? where id=?",
               (hashlib.sha256(cookie.encode()).hexdigest(), document))
    db.execute("update units set decision=null, decided_by=null, rationale=null where job_id=?", (job,))
    db.execute("update jobs set status='CANCELLED' where status in ('QUEUED', 'RUNNING')")
    required = db.execute("select count(*) from units where job_id=? and disposition='NEEDS_REVIEW'",
                          (job,)).fetchone()[0]
    db.commit()
    db.close()
    print(f"checking: {title} ({total} parts, {required} need a decision)", flush=True)

    base = f"http://127.0.0.1:{PORT}"
    with (out / "server.log").open("wb") as log:
        proc = subprocess.Popen(
            [str(backend / ".venv/Scripts/python.exe"), "-m", "uvicorn", "app.main:create_app",
             "--factory", "--host", "127.0.0.1", "--port", str(PORT), "--workers", "1"],
            cwd=backend, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            env=os.environ | {"DATABASE_URL": f"sqlite:///{copy.as_posix()}",
                              "JURIS_REVIEWER_TOKEN": token})
    for _ in range(40):
        try:
            httpx.get(f"{base}/api/v1/health", timeout=5, trust_env=False).raise_for_status()
            break
        except httpx.HTTPError:
            time.sleep(1)
    else:
        raise SystemExit("The test copy did not start. See " + str(out / "server.log"))
    code = subprocess.run(["node", str(here / "review_check.js")], cwd=here, env=os.environ | {
        "OUT": str(out), "TOKEN": token, "COOKIE": cookie, "BASE": base, "TITLE": title,
        "TOTAL": str(total), "REQUIRED": str(required)}).returncode
finally:
    if proc:  # stops only the copy this test started
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    for _ in range(10):
        try:
            for f in out.glob("copy.db*"):
                f.unlink()
            break
        except PermissionError:
            time.sleep(1)
print("screenshots:", out)
print("real jobs and decisions unchanged during the test:", snapshot() == before)
print("database copy deleted:", not copy.exists())
sys.exit(code)
