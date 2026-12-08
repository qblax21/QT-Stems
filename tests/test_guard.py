"""The guard in conftest.py: the app's data paths point at a temp folder, and touching real data fails at once."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

import conftest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app as backend  # noqa: E402
import users  # noqa: E402
import weekly_backup  # noqa: E402

TEMP = Path(tempfile.gettempdir()).resolve()


def test_every_data_path_is_in_a_temp_folder():
    paths = [users.DATA_DIR, backend.DATA_DIR, backend.STEMS_DIR, backend.LIBRARY_DIR, backend.USERS_FILE, backend.SESSIONS_FILE,
             backend.ACTIVITY_FILE, backend.BACKUP_DIR, backend.ERROR_LOG, backend.weekly_backup_folder(), weekly_backup.CONFIG_FILE]
    for p in paths:
        assert ROOT not in p.resolve().parents, p
        assert p.resolve().is_relative_to(TEMP), p
    assert backend.PASSCODE == "" and users.owner_key() == ""  # the real passcode.txt was never read


@pytest.mark.parametrize("touch", [
    lambda: (ROOT / "users.json").read_text(),
    lambda: open(ROOT / "passcode.txt", "rb"),
    lambda: (ROOT / "users.json").write_text("{}"),
    lambda: list((ROOT / "library").iterdir()),
    lambda: os.listdir(ROOT / "stems"),
    lambda: (ROOT / "stems" / "aaaaaaaaaa").mkdir(),
    lambda: (ROOT / "activity.log.1").unlink(),
    lambda: shutil.rmtree(ROOT / "backups"),
    lambda: os.replace(ROOT / "nothing.tmp", ROOT / "sessions-alex.json"),
])
def test_touching_real_data_fails_fast(touch):
    with pytest.raises(conftest.RealDataTouched):
        touch()
    assert conftest.VIOLATIONS  # recorded too, so code that swallows the error still fails the test
    conftest.VIOLATIONS.clear()  # this test meant to do it


def test_swallowed_errors_are_still_caught():
    assert users.load(ROOT / "users.json") == []  # users.load hides read errors...
    assert conftest.VIOLATIONS == ["open users.json"]  # ...but the guard saw it
    conftest.VIOLATIONS.clear()


def test_code_and_temp_files_are_not_blocked(tmp_path):
    assert (ROOT / "app.py").read_text(encoding="utf-8")
    assert (ROOT / "tests").is_dir() and os.listdir(ROOT / "tests")
    (tmp_path / "users.json").write_text("{}")
    assert conftest.real_data_path(ROOT / "users.py") is None and conftest.real_data_path(ROOT / "stems") == "stems"


def test_deleting_a_temp_folder_with_data_like_names_is_allowed(tmp_path, monkeypatch):
    """rmtree on Linux opens 'stems', 'users.json'... by bare name inside the folder being deleted: not real data."""
    junk = tmp_path / "junk"
    for name in ("stems/aaaaaaaaaa", "library", "backups"):
        (junk / name).mkdir(parents=True)
    (junk / "users.json").write_text("{}")
    monkeypatch.chdir(ROOT)  # the bare names would otherwise point at the real data next to the code
    shutil.rmtree(junk)
    assert not junk.exists() and not conftest.VIOLATIONS
