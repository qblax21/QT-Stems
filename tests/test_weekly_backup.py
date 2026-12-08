"""Weekly backups: users file, activity log and every friend's library go to a chosen folder, the newest 4 are kept,
a restore puts back only what is missing (nothing is deleted), and /api/health reports when the last one ran."""
import json
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as backend  # noqa: E402
import users  # noqa: E402
import weekly_backup as wb  # noqa: E402
from test_api import client  # noqa: E402,F401


def song(stems: Path, library: Path, sid: str, owner: str | None, audio=b"a" * 300):
    d = stems / sid
    d.mkdir(parents=True)
    (d / "vocals.mp3").write_bytes(audio)
    (d / "drums.mp3").write_bytes(audio)
    meta = {"title": f"song {sid}", "created": 1000}
    if owner:
        meta["owner"] = owner
    (d / "meta.json").write_text(json.dumps(meta))
    library.mkdir(parents=True, exist_ok=True)
    (library / f"{sid}.mp3").write_bytes(b"orig" + audio)


@pytest.fixture()
def data(tmp_path):
    base = tmp_path / "data"
    stems, library = base / "stems", base / "library"
    stems.mkdir(parents=True)
    users.save(base / "users.json", [{"id": "alex", "name": "Alex", "key": "alexkey123"}, {"id": "bo", "name": "Bo", "key": "bokey99999"}])
    (base / "activity.log").write_text('{"event": "login"}\n')
    (base / "activity.log.1").write_text('{"event": "upload"}\n')
    (base / "sessions-alex.json").write_text(json.dumps({"sessions": [{"name": "warmup"}]}))
    (base / "sessions.json").write_text(json.dumps({"sessions": [{"name": "owner only"}]}))
    song(stems, library, "aaaaaaaaaa", "alex")
    song(stems, library, "bbbbbbbbbb", "bo")
    song(stems, library, "cccccccccc", None)  # an old owner song: not part of the weekly backup
    paths = dict(users_file=base / "users.json", activity_file=base / "activity.log", stems_dir=stems, library_dir=library, data_dir=base)
    return base, paths


def test_folder_is_configurable(tmp_path, monkeypatch):
    cfg = tmp_path / "weekly-backup.json"
    monkeypatch.delenv("QT_WEEKLY_BACKUP_DIR", raising=False)
    assert wb.folder(cfg, tmp_path / "default") == tmp_path / "default"
    assert wb.main(["set-folder", str(tmp_path / "E-drive" / "QT")], base=tmp_path, config_file=cfg) == 0
    assert wb.folder(cfg, tmp_path / "default") == tmp_path / "E-drive" / "QT"
    monkeypatch.setenv("QT_WEEKLY_BACKUP_DIR", str(tmp_path / "from-env"))
    assert wb.folder(cfg, tmp_path / "default") == tmp_path / "from-env"


def test_backup_holds_users_activity_and_every_friends_library(data, tmp_path):
    base, paths = data
    out = wb.make(tmp_path / "dest", **paths)
    names = set(zipfile.ZipFile(out).namelist())
    assert {"manifest.json", "users.json", "activity/activity.log", "activity/activity.log.1", "sessions/sessions-alex.json"} <= names
    for sid in ("aaaaaaaaaa", "bbbbbbbbbb"):
        assert {f"songs/{sid}/vocals.mp3", f"songs/{sid}/drums.mp3", f"songs/{sid}/meta.json", f"library/{sid}.mp3"} <= names
    assert not any("cccccccccc" in n for n in names) and "sessions/sessions.json" not in names  # the owner's own data is not included
    manifest = json.loads(zipfile.ZipFile(out).read("manifest.json"))
    assert manifest["kind"] == "weekly" and manifest["songs"] == 2 and set(manifest["friends"]) == {"alex", "bo"}
    assert not list((tmp_path / "dest").glob(".*partial"))
    with_owner = wb.make(tmp_path / "dest2", include_owner=True, **paths)
    assert "songs/cccccccccc/vocals.mp3" in zipfile.ZipFile(with_owner).namelist()


def test_only_the_newest_four_are_kept_and_nothing_else_is_touched(data, tmp_path, monkeypatch):
    _, paths = data
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "my-notes.txt").write_text("not ours")
    made = [wb.make(dest, now=1_800_000_000 + i * wb.WEEK, **paths).name for i in range(6)]
    assert [p.name for p in wb.list_backups(dest)] == list(reversed(made[2:]))
    assert (dest / "my-notes.txt").read_text() == "not ours"


def test_due_after_a_week(data, tmp_path):
    _, paths = data
    dest = tmp_path / "dest"
    assert wb.due(dest) and wb.last_backup(dest) is None
    wb.make(dest, **paths)
    last = wb.last_backup(dest)
    assert not wb.due(dest, last + wb.WEEK - 60) and wb.due(dest, last + wb.WEEK)


def test_restore_into_an_empty_place_brings_everything_back(data, tmp_path):
    _, paths = data
    out = wb.make(tmp_path / "dest", **paths)
    new = tmp_path / "new"
    target = dict(users_file=new / "users.json", activity_file=new / "activity.log", stems_dir=new / "stems", library_dir=new / "library", data_dir=new)
    report = wb.restore(out, **target)
    assert [p["id"] for p in users.load(new / "users.json")] == ["alex", "bo"]
    assert users.check_key(users.load(new / "users.json")[0]["hash"], "alexkey123")
    assert (new / "activity.log.1").read_text() == '{"event": "upload"}\n'
    assert (new / "stems" / "bbbbbbbbbb" / "vocals.mp3").read_bytes() == b"a" * 300
    assert (new / "library" / "aaaaaaaaaa.mp3").exists() and (new / "sessions-alex.json").exists()
    assert not report["skipped"]


def test_restore_never_replaces_or_deletes_without_overwrite(data, tmp_path):
    base, paths = data
    out = wb.make(tmp_path / "dest", **paths)
    users.save(paths["users_file"], [{"id": "alex", "name": "Alex", "key": "newalexkey1"}, {"id": "cy", "name": "Cy", "key": "cykey12345"}])
    (paths["stems_dir"] / "aaaaaaaaaa" / "vocals.mp3").write_bytes(b"changed")
    (paths["stems_dir"] / "dddddddddd").mkdir()
    dry = wb.restore(out, dry_run=True, **paths)
    assert "friend: bo" in dry["restored"] and [p["id"] for p in users.load(paths["users_file"])] == ["alex", "cy"]
    wb.restore(out, **paths)
    people = {p["id"]: p for p in users.load(paths["users_file"])}
    assert set(people) == {"alex", "cy", "bo"}  # Bo comes back, Cy stays
    assert users.check_key(people["alex"]["hash"], "newalexkey1")  # Alex keeps the passcode set since the backup
    assert (paths["stems_dir"] / "aaaaaaaaaa" / "vocals.mp3").read_bytes() == b"changed"
    assert (paths["stems_dir"] / "dddddddddd").is_dir()
    assert list(base.glob("users.json.before-restore-*"))


def test_restore_with_overwrite_keeps_the_old_copy(data, tmp_path):
    _, paths = data
    out = wb.make(tmp_path / "dest", **paths)
    vocals = paths["stems_dir"] / "aaaaaaaaaa" / "vocals.mp3"
    vocals.write_bytes(b"changed")
    wb.restore(out, overwrite=True, **paths)
    assert vocals.read_bytes() == b"a" * 300
    assert [p.read_bytes() for p in vocals.parent.glob("vocals.mp3.before-restore-*")] == [b"changed"]


def test_restore_ignores_paths_that_escape(tmp_path, data):
    _, paths = data
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("manifest.json", json.dumps({"kind": "weekly"}))
        z.writestr("songs/aaaaaaaaaa/../../../escaped.txt", "x")
        z.writestr("library/../users.json", "x")
        z.writestr("/abs.txt", "x")
    report = wb.restore(evil, **paths)
    assert len(report["ignored"]) == 3 and not report["restored"]
    assert not list(tmp_path.rglob("escaped.txt"))
    not_ours = tmp_path / "other.zip"
    with zipfile.ZipFile(not_ours, "w") as z:
        z.writestr("manifest.json", json.dumps({"app": "qt-stems"}))
    with pytest.raises(ValueError):
        wb.restore(not_ours, **paths)


def test_command_line_restore(data, tmp_path, capsys, monkeypatch):
    base, paths = data
    monkeypatch.delenv("QT_WEEKLY_BACKUP_DIR", raising=False)  # use the default folder under the data folder
    wb.main(["now"], base=base, config_file=tmp_path / "cfg.json")
    made = wb.list_backups(base / "backups" / "weekly")
    assert len(made) == 1
    (paths["library_dir"] / "aaaaaaaaaa.mp3").unlink()
    assert wb.main(["restore", made[0].name, "--dry-run"], base=base, config_file=tmp_path / "cfg.json") == 0
    assert not (paths["library_dir"] / "aaaaaaaaaa.mp3").exists()
    assert wb.main(["restore", made[0].name], base=base, config_file=tmp_path / "cfg.json") == 0
    assert (paths["library_dir"] / "aaaaaaaaaa.mp3").exists()
    assert "Restored 1 item" in capsys.readouterr().out


def test_health_reports_the_last_weekly_backup_time_only(client, monkeypatch, tmp_path):
    monkeypatch.setenv("QT_WEEKLY_BACKUP_DIR", str(tmp_path / "weekly"))
    monkeypatch.setattr(backend, "WEEKLY", {"last": None, "error": None})
    assert client.get("/api/health").json()["last_backup"] is None
    backend.weekly_backup_tick()
    first = client.get("/api/health").json()
    assert first["last_backup"] and abs(first["last_backup"] - time.time()) < 120
    assert str(tmp_path) not in json.dumps(first)
    backend.weekly_backup_tick()  # not due again: no second backup
    assert len(wb.list_backups(tmp_path / "weekly")) == 1


def test_an_unreachable_backup_drive_does_not_break_the_server(client, monkeypatch, tmp_path):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("a file where the folder should be")
    monkeypatch.setenv("QT_WEEKLY_BACKUP_DIR", str(blocker / "weekly"))
    monkeypatch.setattr(backend, "WEEKLY", {"last": None, "error": None})
    backend.weekly_backup_tick()
    assert backend.WEEKLY["error"] and client.get("/api/health").status_code == 200
