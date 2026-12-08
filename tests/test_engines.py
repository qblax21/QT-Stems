"""The separation engine is swappable: Demucs and the Spleeter stub go through exactly the same upload -> queue ->
job -> library path. Neither real model runs here: Demucs's step and the spleeter package are replaced by fakes."""
import json
import sys
import time
import types
from pathlib import Path

import pytest
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as backend  # noqa: E402
import engines  # noqa: E402
from test_api import client  # noqa: E402,F401

FOUR = ("vocals", "drums", "bass", "other")


def fake_demucs(source, work_dir, model, device, stem=""):
    out = work_dir / model / source.stem
    out.mkdir(parents=True)
    for name in ((stem, "no_" + stem) if stem else FOUR):
        (out / f"{name}.mp3").write_bytes(b"demucs " + name.encode())


class FakeSeparator:
    made = []

    def __init__(self, config):
        self.config = config
        FakeSeparator.made.append(config)

    def separate_to_file(self, source, out, codec="wav", bitrate="", filename_format=""):
        names = ("vocals", "accompaniment") if self.config.endswith("2stems") else FOUR
        Path(out).mkdir(parents=True)
        for n in names:
            (Path(out) / f"{n}.{codec}").write_bytes(b"spleeter " + n.encode())


@pytest.fixture()
def fake_models(monkeypatch):
    monkeypatch.setattr(backend, "run_demucs", fake_demucs)
    monkeypatch.setattr(backend, "_detail_quietly", lambda *a, **k: None)
    for route in backend.app.routes:  # the /stems mount was made at import time; aim it at this test's folder
        if getattr(route, "name", "") == "stems":
            monkeypatch.setattr(route, "app", StaticFiles(directory=backend.STEMS_DIR))
    pkg, mod = types.ModuleType("spleeter"), types.ModuleType("spleeter.separator")
    mod.Separator = FakeSeparator
    monkeypatch.setitem(sys.modules, "spleeter", pkg)
    monkeypatch.setitem(sys.modules, "spleeter.separator", mod)
    FakeSeparator.made.clear()


def split(client, **form):
    r = client.post("/api/demucs/separate", files={"file": ("Song.mp3", b"original audio", "audio/mpeg")}, data=form)
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]
    for _ in range(200):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            return job_id, job
        time.sleep(0.02)
    raise AssertionError("job never finished")


@pytest.mark.parametrize("name", ["demucs", "spleeter"])
def test_both_engines_run_through_the_same_job_path(client, fake_models, monkeypatch, name):
    monkeypatch.setattr(backend, "ENGINE_NAME", name)
    job_id, job = split(client)
    assert job["status"] == "done" and job["stage"] == "done" and job["percent"] == 100.0
    assert sorted(job["outputs"]) == sorted(FOUR)
    song = backend.STEMS_DIR / job_id
    assert sorted(p.stem for p in song.glob("*.mp3")) == sorted(FOUR)
    assert (song / "vocals.mp3").read_bytes() == f"{name} vocals".encode()
    meta = json.loads((song / "meta.json").read_text())
    assert meta["engine"] == name and meta["title"] == "Song" and meta["owner"] == "owner"
    assert (backend.LIBRARY_DIR / f"{job_id}.mp3").read_bytes() == b"original audio"
    assert [s["id"] for s in client.get("/api/library").json()["songs"]] == [job_id]
    assert client.get(f"/stems/{job_id}/vocals.mp3").content == f"{name} vocals".encode()
    assert client.get("/api/health").json()["engine"] == name


@pytest.mark.parametrize("name", ["demucs", "spleeter"])
def test_both_engines_do_a_vocals_only_split(client, fake_models, monkeypatch, name):
    monkeypatch.setattr(backend, "ENGINE_NAME", name)
    _, job = split(client, stem="vocals")
    assert job["status"] == "done" and sorted(job["outputs"]) == ["no_vocals", "vocals"]
    if name == "spleeter":
        assert FakeSeparator.made == ["spleeter:2stems"]


def test_requests_an_engine_cannot_do_are_refused_before_queueing(client, fake_models, monkeypatch):
    monkeypatch.setattr(backend, "ENGINE_NAME", "spleeter")
    for form in ({"stem": "drums"}, {"model": "htdemucs_6s"}):
        r = client.post("/api/demucs/separate", files={"file": ("a.mp3", b"x", "audio/mpeg")}, data=form)
        assert r.status_code == 400 and "Spleeter" in r.json()["detail"]
    assert backend.JOBS == {}


def test_a_missing_engine_fails_the_job_with_a_clear_message(client, monkeypatch):
    monkeypatch.setattr(backend, "_detail_quietly", lambda *a, **k: None)
    monkeypatch.setitem(sys.modules, "spleeter", None)  # as if it were not installed
    monkeypatch.setattr(backend, "ENGINE_NAME", "spleeter")
    job_id, job = split(client)
    assert job["status"] == "error" and "Spleeter is not installed" in job["error"]
    assert not (backend.STEMS_DIR / job_id).exists()


def test_engine_choice_and_typos(monkeypatch):
    monkeypatch.delenv("QT_ENGINE", raising=False)
    assert engines.chosen() == "demucs"
    monkeypatch.setenv("QT_ENGINE", " Spleeter ")
    assert engines.chosen() == "spleeter"
    with pytest.raises(ValueError, match="Unknown QT_ENGINE"):
        engines.make("lalal-ai")
    assert isinstance(engines.make("spleeter"), engines.SeparationEngine)
    assert isinstance(backend.engine(), engines.DemucsEngine)
