"""Keeping a project file safe: automatic copies on this computer, and warnings when the file sits in a
folder that a sync service (Dropbox, OneDrive...) copies between computers.

A copy is taken when the project is opened and then every few minutes while it changes, in the
background, with SQLite's own backup so the copy is whole even while the file is being written.
Copies live outside the project folder (in the user's local app data), so a sync conflict or a
deleted folder cannot take them too. The newest eight are kept, and the newest of each of the last
seven days."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

KEEP_NEWEST = 8
KEEP_DAYS = 7
EVERY_SECONDS = 600

SYNC_NAMES = {"dropbox": "Dropbox", "onedrive": "OneDrive", "google drive": "Google Drive",
              "googledrive": "Google Drive", "my drive": "Google Drive", "icloud drive": "iCloud Drive",
              "iclouddrive": "iCloud Drive", "box": "Box", "box sync": "Box"}
# Names sync services give a second copy when two computers changed the file at once.
CONFLICT = re.compile(r"conflict|conflito|conflicto|-(desktop|laptop)-[a-z0-9]+", re.IGNORECASE)


def backup_root() -> Path:
    if os.environ.get("ESTIMATOR_BACKUPS"):
        return Path(os.environ["ESTIMATOR_BACKUPS"])
    base = os.environ.get("LOCALAPPDATA") or os.path.join(Path.home(), ".local", "share")
    return Path(base) / "Estimator" / "Backups"


def backup_folder(path: Path) -> Path:
    """Copies of one project: its name plus a short hash of where it is, so two projects of the same
    name in different folders keep their copies apart."""
    tag = hashlib.sha1(str(Path(path).resolve()).lower().encode()).hexdigest()[:8]
    return backup_root() / f"{Path(path).stem}-{tag}"


def list_backups(path: Path) -> list[dict]:
    folder = backup_folder(path)
    if not folder.exists():
        return []
    out = []
    for f in sorted(folder.glob("*.estimator"), reverse=True):
        try:
            at = datetime.strptime(f.stem[:15], "%Y%m%d-%H%M%S")
        except ValueError:
            continue
        out.append({"file": str(f), "name": f.name, "at": at.isoformat(timespec="seconds"),
                    "size": f.stat().st_size})
    return out


def _rotate(folder: Path) -> None:
    files = sorted(folder.glob("*.estimator"), reverse=True)
    keep = set(files[:KEEP_NEWEST])
    days: dict[str, Path] = {}
    for f in files:
        days.setdefault(f.stem[:8], f)
    for day in sorted(days, reverse=True)[:KEEP_DAYS]:
        keep.add(days[day])
    for f in files:
        if f not in keep:
            with contextlib.suppress(OSError):
                f.unlink()


def take_backup(path: Path) -> Path | None:
    """Copy the project now (safe while it is open and being written). Returns the copy, or None if it
    could not be made: a copy is a safety net and never stops the work."""
    folder = backup_folder(path)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest, n = folder / f"{stamp}.estimator", 1
        while dest.exists():
            n += 1
            dest = folder / f"{stamp}-{n}.estimator"
        tmp = dest.with_suffix(".part")
        src = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst, pages=2048, sleep=0.005)
            finally:
                dst.close()
        finally:
            src.close()
        os.replace(tmp, dest)
        _rotate(folder)
        return dest
    except (OSError, sqlite3.Error):
        return None


class Backups:
    """Takes copies of one open project in the background: at open, then at most every EVERY_SECONDS
    while it keeps changing."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.last = 0.0
        self.changed = True
        self.running = False
        self.last_file: Path | None = None
        self._lock = threading.Lock()

    def touch(self) -> None:
        self.changed = True
        if time.monotonic() - self.last >= EVERY_SECONDS:
            self.start()

    def start(self) -> None:
        with self._lock:
            if self.running or not self.changed:
                return
            self.running = True
            self.changed = False
            self.last = time.monotonic()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            got = take_backup(self.path)
            if got:
                self.last_file = got
            else:
                self.changed = True
        finally:
            self.running = False

    def wait(self, seconds: float = 30) -> None:
        end = time.monotonic() + seconds
        while self.running and time.monotonic() < end:
            time.sleep(0.02)


def sync_service(path: Path) -> str:
    """The sync service whose folder holds the file ('' if none is seen)."""
    p = Path(path).resolve()
    for part in p.parts:
        name = SYNC_NAMES.get(part.lower().strip())
        if name:
            return name
        low = part.lower()
        if low.startswith("onedrive - ") or low.startswith("dropbox ("):
            return "OneDrive" if low.startswith("onedrive") else "Dropbox"
    for parent in p.parents:
        if (parent / ".dropbox").exists() or (parent / ".dropbox.cache").exists():
            return "Dropbox"
    return ""


def conflicted_copies(path: Path) -> list[str]:
    """Other copies of this project next to it that a sync service made when two computers changed it."""
    p = Path(path)
    stem = p.stem.lower()
    out = []
    try:
        for f in p.parent.iterdir():
            if f == p or not f.name.lower().startswith(stem) or not f.name.lower().endswith(".estimator"):
                continue
            rest = f.name[len(p.stem):]
            if CONFLICT.search(rest):
                out.append(f.name)
    except OSError:
        pass
    return sorted(out)


def file_safety(path: Path, backups: Backups | None) -> dict:
    sync = sync_service(path)
    found = list_backups(path)
    return {
        "sync": sync,
        "conflicts": conflicted_copies(path),
        "backup_folder": str(backup_folder(path)),
        "backups": len(found),
        "last_backup": found[0]["at"] if found else None,
        "advice": (f"This project is in a {sync} folder. Only one computer should have it open at a time: "
                   "Estimator keeps a lock file, but a sync service can take a few seconds to pass it on."
                   if sync else ""),
    }
