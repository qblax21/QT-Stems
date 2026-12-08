"""Weekly backups of what can't be re-made without your friends: the users file, the activity log, and every
friend's library (their split songs, their original uploads and their saved sessions). The newest 4 are kept.

The folder can be anything, including another drive. It comes from, in order:
    1. the QT_WEEKLY_BACKUP_DIR environment variable
    2. weekly-backup.json next to this file: {"folder": "D:\\\\QT Backups"}   (python weekly_backup.py set-folder ...)
    3. backups/weekly next to this file

    python weekly_backup.py where                 show the folder and the backups in it
    python weekly_backup.py set-folder "D:\\QT"   back up there from now on (the backend picks it up within the hour)
    python weekly_backup.py now                   make one now
    python weekly_backup.py restore FILE.zip      put back whatever is missing (add --dry-run to only look,
                                                  --overwrite to replace what is there; replaced files are kept
                                                  next to the originals as *.before-restore-<time>)

The backend makes one by itself when the newest is a week old. The owner's own songs are not included (they
are covered by your normal PC backups and can be split again); add --include-owner to `now` to take them too.
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

import users

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = users.DATA_DIR / "weekly-backup.json"
KEEP = 4
WEEK = 7 * 24 * 3600
PREFIX = "qt-weekly-"
NAME_RE = re.compile(r"^qt-weekly-\d{8}-\d{6}(-\d+)?\.zip$")
SONG_RE = re.compile(r"^[0-9a-f]{10}$")
FILE_RE = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,120}"
MEMBER_RE = re.compile(
    rf"^(manifest\.json|users\.json|activity/activity\.log(\.[1-9])?|sessions/sessions-[a-z0-9][a-z0-9_-]{{0,31}}\.json"
    rf"|songs/[0-9a-f]{{10}}/{FILE_RE}|library/[0-9a-f]{{10}}\.[A-Za-z0-9]{{1,8}})$"
)
STORED = {".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac"}  # already compressed: zipping them again only costs time


def folder(config_file: Path = CONFIG_FILE, default: Path = users.DATA_DIR / "backups" / "weekly") -> Path:
    env = os.environ.get("QT_WEEKLY_BACKUP_DIR", "").strip()
    if env:
        return Path(env)
    try:
        chosen = str(json.loads(config_file.read_text(encoding="utf-8")).get("folder", "")).strip()
        if chosen:
            return Path(chosen)
    except Exception:
        pass
    return default


def list_backups(dest: Path) -> list:
    """Newest first. Only files this tool wrote are listed (and ever deleted)."""
    try:
        items = [p for p in dest.iterdir() if p.is_file() and NAME_RE.match(p.name)]
    except OSError:
        return []
    return sorted(items, key=lambda p: p.name, reverse=True)


def created(path: Path) -> float:
    m = re.match(r"qt-weekly-(\d{8}-\d{6})", path.name)
    return time.mktime(time.strptime(m.group(1), "%Y%m%d-%H%M%S")) if m else path.stat().st_mtime


def last_backup(dest: Path):
    items = list_backups(dest)
    return created(items[0]) if items else None


def due(dest: Path, now: float | None = None) -> bool:
    last = last_backup(dest)
    return last is None or (now or time.time()) - last >= WEEK


def make(dest: Path, users_file: Path, activity_file: Path, stems_dir: Path, library_dir: Path, data_dir: Path,
         include_owner: bool = False, keep: int = KEEP, now: float | None = None) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    out, n = dest / f"{PREFIX}{stamp}.zip", 1
    while out.exists():
        out, n = dest / f"{PREFIX}{stamp}-{n}.zip", n + 1
    partial = out.with_name("." + out.name + ".partial")  # a half-written backup never looks like a real one
    friends = [f["id"] for f in users.load(users_file)]
    songs = 0
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as z:
            if users_file.is_file():
                z.write(users_file, "users.json")
            for i in range(3, 0, -1):
                rotated = activity_file.with_name(f"{activity_file.name}.{i}")
                if rotated.is_file():
                    z.write(rotated, f"activity/activity.log.{i}")
            if activity_file.is_file():
                z.write(activity_file, "activity/activity.log")
            for uid in friends:
                s = data_dir / f"sessions-{uid}.json"
                if s.is_file():
                    z.write(s, f"sessions/{s.name}")
            if stems_dir.is_dir():
                for d in sorted(stems_dir.iterdir()):
                    if not (d.is_dir() and SONG_RE.match(d.name)):
                        continue
                    owner = users.song_owner(d)
                    if owner not in friends and not (include_owner and owner == users.OWNER_ID):
                        continue
                    for f in sorted(d.iterdir()):
                        if f.is_file() and re.fullmatch(FILE_RE, f.name):
                            z.write(f, f"songs/{d.name}/{f.name}", zipfile.ZIP_STORED if f.suffix.lower() in STORED else zipfile.ZIP_DEFLATED)
                    for f in library_dir.glob(d.name + ".*"):
                        if f.is_file():
                            z.write(f, f"library/{f.name}", zipfile.ZIP_STORED)
                    songs += 1
            z.writestr("manifest.json", json.dumps({"app": "qt-stems", "kind": "weekly", "format": 1, "created": time.time(),
                                                    "friends": friends, "songs": songs, "include_owner": include_owner}))
        partial.replace(out)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    for old in list_backups(dest)[keep:]:
        old.unlink(missing_ok=True)
    return out


def _put(data: bytes, target: Path, overwrite: bool, dry: bool, stamp: str, report: dict, kind: str):
    if target.exists():
        if not overwrite:
            report["skipped"].append(f"{kind}: {target.name}")
            return
        if not dry:
            shutil.copy2(target, target.with_name(f"{target.name}.before-restore-{stamp}"))
    if not dry:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".restoring")
        tmp.write_bytes(data)
        tmp.replace(target)
    report["restored"].append(f"{kind}: {target.name}")


def restore(zip_path: Path, users_file: Path, activity_file: Path, stems_dir: Path, library_dir: Path, data_dir: Path,
            overwrite: bool = False, dry_run: bool = False) -> dict:
    """Put a weekly backup back. Nothing is ever deleted. By default only what is missing is restored (friends missing
    from the users file are added; existing files are left alone). With overwrite, files are replaced and the old
    version is kept beside it as *.before-restore-<time>."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    report = {"restored": [], "skipped": [], "ignored": [], "dry_run": dry_run}
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if "manifest.json" not in names or json.loads(z.read("manifest.json")).get("kind") != "weekly":
            raise ValueError("That is not a QT Stems weekly backup.")
        for name in names:
            if not MEMBER_RE.match(name) or name == "manifest.json":
                if name != "manifest.json":
                    report["ignored"].append(name)
                continue
            data = z.read(name)
            if name == "users.json":
                saved = json.loads(data).get("users", [])
                current = users.load(users_file) if users_file.exists() else []
                if overwrite or not current:
                    _put(data, users_file, overwrite, dry_run, stamp, report, "users")
                    continue
                have = {p["id"] for p in current}
                missing = [u for u in saved if isinstance(u, dict) and u.get("id") not in have]
                for u in saved:
                    if isinstance(u, dict) and u.get("id") in have:
                        report["skipped"].append(f"friend: {u.get('id')}")
                if missing and not dry_run:
                    shutil.copy2(users_file, users_file.with_name(f"{users_file.name}.before-restore-{stamp}"))
                    raw = json.loads(users_file.read_text(encoding="utf-8"))
                    raw["users"] = raw.get("users", []) + missing
                    tmp = users_file.with_name(users_file.name + ".restoring")
                    tmp.write_text(json.dumps(raw, indent=2), encoding="utf-8")
                    tmp.replace(users_file)
                report["restored"] += [f"friend: {u.get('id')}" for u in missing]
            elif name.startswith("activity/"):
                _put(data, activity_file.with_name(activity_file.name + name[len("activity/activity.log"):]), overwrite, dry_run, stamp, report, "activity log")
            elif name.startswith("sessions/"):
                _put(data, data_dir / name.split("/", 1)[1], overwrite, dry_run, stamp, report, "sessions")
            elif name.startswith("songs/"):
                _, song, fname = name.split("/")
                _put(data, stems_dir / song / fname, overwrite, dry_run, stamp, report, f"song {song}")
            elif name.startswith("library/"):
                _put(data, library_dir / name.split("/", 1)[1], overwrite, dry_run, stamp, report, "upload")
    return report


# ---- command line -------------------------------------------------------------------------------------------

def main(argv=None, base: Path = users.DATA_DIR, config_file: Path | None = None) -> int:
    config_file = config_file or base / "weekly-backup.json"
    paths = dict(users_file=base / "users.json", activity_file=base / "activity.log", stems_dir=base / "stems",
                 library_dir=base / "library", data_dir=base)
    ap = argparse.ArgumentParser(prog="weekly_backup.py", description="Weekly backups of friends' data.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("where", help="show the backup folder and what is in it")
    s = sub.add_parser("set-folder", help="choose the backup folder (any drive)")
    s.add_argument("folder")
    n = sub.add_parser("now", help="make a backup now")
    n.add_argument("--include-owner", action="store_true", help="also back up your own songs")
    r = sub.add_parser("restore", help="restore a backup")
    r.add_argument("zip")
    r.add_argument("--overwrite", action="store_true", help="replace files that exist (old copies are kept)")
    r.add_argument("--dry-run", action="store_true", help="only show what would happen")
    args = ap.parse_args(argv)
    dest = folder(config_file, base / "backups" / "weekly")

    if args.cmd == "set-folder":
        config_file.write_text(json.dumps({"folder": str(Path(args.folder))}, indent=2), encoding="utf-8")
        print(f"Weekly backups will go to {Path(args.folder)}" + ("" if Path(args.folder).is_dir() else " (it will be created on the first backup)"))
        if os.environ.get("QT_WEEKLY_BACKUP_DIR"):
            print("Note: QT_WEEKLY_BACKUP_DIR is set in this environment and wins over this setting.")
        return 0
    if args.cmd == "where":
        items = list_backups(dest)
        print(f"Folder: {dest}")
        for p in items:
            print(f"  {p.name}  {p.stat().st_size / 1e6:,.1f} MB")
        print("  (no backups yet)" if not items else f"  newest kept: {KEEP}")
        return 0
    if args.cmd == "now":
        out = make(dest, include_owner=args.include_owner, **paths)
        print(f"Saved {out} ({out.stat().st_size / 1e6:,.1f} MB)")
        return 0
    zip_path = Path(args.zip)
    if not zip_path.is_file() and (dest / args.zip).is_file():
        zip_path = dest / args.zip
    try:
        report = restore(zip_path, overwrite=args.overwrite, dry_run=args.dry_run, **paths)
    except (ValueError, zipfile.BadZipFile, OSError) as e:
        print(f"Could not restore: {e}")
        return 1
    verb = "Would restore" if args.dry_run else "Restored"
    print(f"{verb} {len(report['restored'])} item(s); left {len(report['skipped'])} existing item(s) alone"
          + ("" if args.overwrite else " (use --overwrite to replace them)") + ".")
    for line in report["restored"]:
        print("  +", line)
    if report["ignored"]:
        print(f"Ignored {len(report['ignored'])} unexpected file(s) in the zip.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
