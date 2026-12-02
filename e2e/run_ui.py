"""Browser test of the whole app. Needs Ollama running, Edge and Node.js.

Usage (from the project folder):
    cd e2e
    npm.cmd install
    ..\\backend\\.venv\\Scripts\\python.exe run_ui.py [id of a PDF in the library]

Starts the app on a temporary COPY of the database, runs ui.js in Edge, then
stops the app. Your real data is not changed. Screenshots, downloads and
results.json are written to e2e/output/<time>. Takes about four minutes.
"""
import os, re, secrets, socket, sqlite3, subprocess, sys, time
from pathlib import Path

import httpx

PORT = 8010  # not 8000, so the real app can stay open
sys.stdout.reconfigure(encoding="utf-8")
here = Path(__file__).resolve().parent
root = here.parent
real = Path(os.environ["LOCALAPPDATA"]) / "JurisSimplify" / "jurissimplify.db"
out = here / "output" / time.strftime("%Y%m%d-%H%M%S")
out.mkdir(parents=True)
src = sqlite3.connect(f"file:{real.as_posix()}?mode=ro", uri=True)
dst = sqlite3.connect(out / "copy.db")
src.backup(dst)
src.close()
# In the copy only, so that it does not process your unfinished jobs.
dst.execute("update jobs set status='CANCELLED' where status in ('QUEUED', 'RUNNING')")
dst.commit()
dst.close()
print("output folder:", out, flush=True)


def snapshot():
    db = sqlite3.connect(f"file:{real.as_posix()}?mode=ro", uri=True)
    try:
        return (db.execute("select id, status, reviewer from jobs order by id").fetchall(),
                db.execute("select count(*) from units").fetchone(),
                db.execute("select count(*) from units where decision is not null").fetchone())
    finally:
        db.close()


def stop(message):
    (out / "copy.db").unlink(missing_ok=True)
    raise SystemExit(message)


try:
    httpx.get("http://127.0.0.1:11434/api/version", timeout=5, trust_env=False).raise_for_status()
except httpx.HTTPError:
    stop("Ollama is not running. Open Ollama, then run this again.")
with socket.socket() as probe:
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        probe.bind(("127.0.0.1", PORT))
    except OSError as error:
        stop(f"Port {PORT} is in use ({error}).")

before = snapshot()
base = f"http://127.0.0.1:{PORT}"
token = secrets.token_urlsafe(18)
backend = root / "backend"
log = out / "server.log"
with log.open("wb") as f:
    proc = subprocess.Popen(
        [str(backend / ".venv/Scripts/python.exe"), "-m", "uvicorn", "app.main:create_app",
         "--factory", "--host", "127.0.0.1", "--port", str(PORT), "--workers", "1"],
        cwd=backend, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        env=os.environ | {"DATABASE_URL": f"sqlite:///{(out / 'copy.db').as_posix()}",
                          "JURIS_REVIEWER_TOKEN": token})
code = 1
try:
    for _ in range(60):
        try:
            print("health:", httpx.get(f"{base}/api/v1/health", timeout=5, trust_env=False).json(), flush=True)
            break
        except httpx.TransportError:
            time.sleep(1)
    else:
        raise SystemExit("The app did not start:\n" + log.read_text(errors="replace"))
    code = subprocess.run(["node", str(here / "ui.js")], cwd=here, env=os.environ | {
        "OUT": str(out), "TOKEN": token, "BASE": base,
        "PDF_ID": sys.argv[1] if len(sys.argv) > 1 else "12801"}).returncode
finally:
    # Stops only the app this test started.
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    for _ in range(10):  # the copy holds judgment text, so do not leave it behind
        try:
            (out / "copy.db").unlink(missing_ok=True)
            break
        except PermissionError:
            time.sleep(1)
errors = [l for l in log.read_text(errors="replace").splitlines() if re.search(r"Traceback|ERROR|Exception", l)]
print("server log error lines:", len(errors), errors[:8])
# This can also be False if you used the app while the test was running.
print("real database unchanged during the test:", snapshot() == before)
print("database copy deleted:", not (out / "copy.db").exists())
sys.exit(code)
