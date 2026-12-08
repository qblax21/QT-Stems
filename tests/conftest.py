"""Keep every test away from real data.

Before any app module is imported, QT_DATA_DIR (and the weekly backup folder) are pointed at a fresh temp folder, so
users.json, passcode.txt, stems/, library/, sessions, logs and backups all resolve there. A Python audit hook then
watches every file open, listing, delete, rename and folder creation: touching the real data next to the code raises
at once, and the test that did it fails even if the code under test swallowed the error.
"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_TMP = Path(tempfile.mkdtemp(prefix="qt-test-data-"))
os.environ["QT_DATA_DIR"] = str(_TMP)
os.environ["QT_WEEKLY_BACKUP_DIR"] = str(_TMP / "weekly-backups")
os.environ["QT_AUTOBACKUP"] = "0"
os.environ.pop("QT_PASSCODE", None)  # an owner passcode from the developer's shell must not leak into tests

_ROOT_TEXT = os.path.normcase(str(ROOT)) + os.sep
_PROTECTED = re.compile(  # relative to ROOT, normalised to forward slashes and lower case
    r"^(stems|library|backups)(/|$)"
    r"|^(users\.json|passcode\.txt|sessions(-[^/]+)?\.json|activity\.log[^/]*|last_error\.txt|weekly-backup\.json|invites\.json)$"
)
_WATCHED = {"open", "os.listdir", "os.scandir", "os.remove", "os.unlink", "os.rmdir", "os.rename", "os.replace",
            "os.mkdir", "shutil.rmtree", "shutil.copyfile", "shutil.move", "os.truncate"}
VIOLATIONS = []


class RealDataTouched(RuntimeError):
    pass


def real_data_path(path) -> str | None:
    """The real data file this path points at, or None."""
    if isinstance(path, int):
        return None
    try:
        text = os.fsdecode(os.fspath(path))
    except TypeError:
        return None
    full = os.path.normcase(os.path.abspath(text))
    if not full.startswith(_ROOT_TEXT):
        return None
    rel = full[len(_ROOT_TEXT):].replace("\\", "/")
    return rel if _PROTECTED.match(rel) else None


def _inside_rmtree() -> bool:
    """On Linux, shutil.rmtree opens entries by bare name relative to an already-open folder (its own path was checked
    by the shutil.rmtree event). Those names must not be read as relative to the working directory."""
    f = sys._getframe(2)
    for _ in range(6):
        if f is None:
            return False
        if f.f_code.co_name.startswith("_rmtree") and f.f_code.co_filename.endswith("shutil.py"):
            return True
        f = f.f_back
    return False


def _hook(event, args):
    if event not in _WATCHED or not args:
        return
    for candidate in args[:2] if event in ("os.rename", "os.replace", "shutil.copyfile", "shutil.move") else args[:1]:
        rel = real_data_path(candidate)
        if rel and not (isinstance(candidate, (str, bytes)) and not os.path.isabs(candidate) and _inside_rmtree()):
            VIOLATIONS.append(f"{event} {rel}")
            raise RealDataTouched(f"A test touched real data: {event} {rel}. Use the temp data folder (QT_DATA_DIR).")


sys.addaudithook(_hook)


@pytest.fixture(autouse=True)
def _no_real_data():
    VIOLATIONS.clear()
    yield
    if VIOLATIONS:
        found = sorted(set(VIOLATIONS))
        VIOLATIONS.clear()
        pytest.fail(f"Test touched real data next to the code: {found}", pytrace=False)


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)
