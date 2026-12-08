"""Stem separation engines. The job path in app.py only talks to SeparationEngine, so the model behind it can change
without touching uploads, the queue, the library or the player.

Pick one with QT_ENGINE (default "demucs"):
    demucs    Demucs v4 on this PC (the models in app.py)
    spleeter  Deezer's Spleeter (stub: needs `pip install spleeter`, which is not installed here). 4 stems, or
              vocals + accompaniment for "what to split: vocals". Lower quality than Demucs; see docs/MODEL_LICENCES.md
              for why it may matter later.

An engine gets the uploaded file and an empty work folder and returns the stem files it wrote there, named after
the stem (vocals.mp3, drums.wav, no_vocals.mp3...). It raises ValueError for a request it can't do (shown to the user
as a 400) and RuntimeError when separation fails.
"""
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

STEMS = {"vocals", "drums", "bass", "other", "guitar", "piano"}
AUDIO = {".wav", ".mp3", ".flac"}


class SeparationEngine(ABC):
    name = ""

    def check(self, model: str, stem: str) -> None:
        """Raise ValueError if this engine can't do the request. Called before the upload is queued."""

    @abstractmethod
    def separate(self, source: Path, work_dir: Path, model: str, device: str, stem: str = "") -> list:
        """Split source and return the stem files (Paths) written under work_dir."""


def stem_files(folder: Path) -> list:
    allowed = STEMS | {"no_" + s for s in STEMS}
    files = [p for p in folder.iterdir() if p.is_file() and p.stem.lower() in allowed and p.suffix.lower() in AUDIO] if folder.is_dir() else []
    if not files:
        raise RuntimeError(f"No separated stem audio files found inside: {folder}")
    return sorted(files, key=lambda p: p.stem.lower())


class DemucsEngine(SeparationEngine):
    """Demucs runs in this process. The run and collect steps are passed in so app.py keeps its progress hooks."""
    name = "demucs"

    def __init__(self, run: Callable, collect: Callable):
        self._run, self._collect = run, collect

    def separate(self, source, work_dir, model, device, stem=""):
        self._run(source, work_dir, model, device, stem)
        return self._collect(source, work_dir, model)


class SpleeterEngine(SeparationEngine):
    """Stub for Deezer's Spleeter. It is wired through the same job path but Spleeter itself is not installed."""
    name = "spleeter"

    def check(self, model, stem):
        if stem and stem != "vocals":
            raise ValueError("Spleeter can only split out vocals on their own. Pick 'everything' or 'vocals'.")
        if model == "htdemucs_6s":
            raise ValueError("Spleeter has no 6-stem model (no guitar or piano).")

    def separate(self, source, work_dir, model, device, stem=""):
        try:
            from spleeter.separator import Separator
        except Exception as e:
            raise RuntimeError("Spleeter is not installed. Run: python -m pip install spleeter (or set QT_ENGINE=demucs).") from e
        out = work_dir / "spleeter"
        Separator("spleeter:2stems" if stem == "vocals" else "spleeter:4stems").separate_to_file(
            str(source), str(out), codec="mp3", bitrate="256k", filename_format="{instrument}.{codec}")
        if stem == "vocals":  # Spleeter calls the backing track "accompaniment"; the app expects no_<stem>
            acc = next(out.glob("accompaniment.*"), None)
            if acc:
                acc.rename(acc.with_name("no_vocals" + acc.suffix))
        return stem_files(out)


ENGINES = {"demucs": DemucsEngine, "spleeter": SpleeterEngine}


def chosen() -> str:
    return (os.environ.get("QT_ENGINE") or "demucs").strip().lower()


def make(name: str, **demucs_steps) -> SeparationEngine:
    if name not in ENGINES:
        raise ValueError(f"Unknown QT_ENGINE '{name}'. Choose one of: {', '.join(sorted(ENGINES))}.")
    return DemucsEngine(**demucs_steps) if name == "demucs" else ENGINES[name]()
