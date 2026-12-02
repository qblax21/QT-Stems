"""The owner's activity log: who signed in, guessed wrong, got locked out, uploaded and finished, without secrets or audio."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as backend  # noqa: E402
from test_api import client, make_song  # noqa: E402,F401
from test_users import ALEX, OWN, two  # noqa: E402,F401


REAL_RUN_JOB = backend.run_job


def events():
    return [e["event"] for e in reversed(backend.recent_activity(50))]  # oldest first


def raw():
    return backend.ACTIVITY_FILE.read_text(encoding="utf-8")


def test_sign_ins_are_logged_once_per_person_per_address(two):
    client, *_ = two
    for _ in range(3):
        client.get("/api/auth-check", headers=ALEX)
    client.get("/api/auth-check", headers=OWN)
    assert events() == ["login", "login"]
    assert [e["user"] for e in backend.recent_activity()] == ["owner", "alex"]


def test_wrong_passcodes_and_the_lockout_are_logged_without_the_guess(two):
    client, *_ = two
    for _ in range(backend.MAX_FAILS + 2):
        client.get("/api/library", headers={"X-QT-Key": "guess-guess-1"})
    assert events() == ["login_failed"] * backend.MAX_FAILS + ["lockout"]
    assert "guess-guess-1" not in raw()


def test_uploads_and_finished_jobs_are_logged_per_friend(two, monkeypatch, tmp_path):
    client, *_ = two
    started = []
    monkeypatch.setattr(backend, "run_job", lambda *a, **k: started.append(a))
    job = client.post("/api/demucs/separate", files={"file": ("my song.mp3", b"ID3" + b"\x00" * 2000, "audio/mpeg")}, headers=ALEX).json()["job_id"]
    up = backend.recent_activity()[0]
    assert (up["event"], up["user"], up["job"], up["file"]) == ("upload", "alex", job, "my song.mp3")
    assert "ID3" not in raw()  # no audio in the log
    # a finished and a failed job, run for real with Demucs stubbed out (the fixture keeps every folder in tmp_path)
    monkeypatch.setattr(backend, "run_job", REAL_RUN_JOB)
    src = tmp_path / "in.mp3"
    src.write_bytes(b"abc")
    out = tmp_path / "work"
    (out / "htdemucs" / "in").mkdir(parents=True)
    (out / "htdemucs" / "in" / "vocals.mp3").write_bytes(b"v")
    monkeypatch.setattr(backend, "run_demucs", lambda *a, **k: None)
    monkeypatch.setattr(backend, "_detail_quietly", lambda *a, **k: None)
    backend.JOBS["dddddddddd"] = {"status": "queued", "_total": 0, "_done": 0}
    assert backend.STEMS_DIR.is_relative_to(tmp_path.parent)
    backend.run_job("dddddddddd", src, out, "htdemucs", "cpu", "", "Hi", "alex")
    monkeypatch.setattr(backend, "run_demucs", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("GPU fell over")))
    backend.JOBS["eeeeeeeeee"] = {"status": "queued", "_total": 0, "_done": 0}
    backend.run_job("eeeeeeeeee", src, tmp_path / "work2", "htdemucs", "cpu", "", "Hi", "alex")
    done, failed = backend.recent_activity()[1], backend.recent_activity()[0]
    assert (done["event"], done["user"], done["job"]) == ("job_done", "alex", "dddddddddd")
    assert (failed["event"], failed["user"], "GPU fell over" in failed["error"]) == ("job_failed", "alex", True)


def test_only_the_owner_can_read_the_log_and_it_shows_the_last_50(two):
    client, *_ = two
    for i in range(60):
        backend.activity("login", user="alex", ip=f"10.0.0.{i}")
    assert client.get("/api/activity", headers=ALEX).status_code == 403
    feed = client.get("/api/activity", headers=OWN).json()["events"]
    assert len(feed) == 50 and feed[0]["ip"] == "10.0.0.59" and feed[0]["name"] == "Alex"


def test_the_log_rotates_and_never_holds_passcodes(two, monkeypatch):
    client, *_ = two
    monkeypatch.setattr(backend, "_ACTIVITY", {"path": None, "logger": None})
    for i in range(12000):  # well over 1 MB
        backend.activity("login", user="alex", ip="10.0.0.1", note="x" * 80)
    files = sorted(p.name for p in backend.ACTIVITY_FILE.parent.glob("activity.log*"))
    assert files[:2] == ["activity.log", "activity.log.1"] and len(files) <= 4
    assert all(p.stat().st_size <= 1_100_000 for p in backend.ACTIVITY_FILE.parent.glob("activity.log*"))
    assert len(backend.recent_activity(50)) == 50
    text = "".join(p.read_text() for p in backend.ACTIVITY_FILE.parent.glob("activity.log*"))
    assert "alexkey123" not in text and "ownerkey1" not in text
    json.loads(backend.ACTIVITY_FILE.read_text().splitlines()[-1])
