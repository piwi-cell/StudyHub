"""Null-Backend für Linux und die Tests: öffnet und zeigt nichts, merkt sich aber jeden Aufruf in CALLS.

Sperren funktionieren echt (flock), weil die App sich darauf verlässt, dass nur ein Abgleich läuft.
Hintergrund-Jobs werden als Plist in STUDYHUB_JOBS_DIR geschrieben (Standard: Temp-Ordner, nie
~/Library/LaunchAgents); ob ein Job „läuft“, steht nur in ACTIVE.
"""

import os
import tempfile
from pathlib import Path

from . import _launchd
from ._posix import is_locked, lock, try_lock  # noqa: F401 (Teil der Backend-Schnittstelle)
from .base import Capabilities, Job

CALLS: list[tuple] = []  # (Funktion, Argumente …), z. B. ("reveal", "/pfad/datei.pdf")
ACTIVE: set[str] = set()  # Labels der Jobs, die gerade „geladen“ sind


def open_path(path: Path) -> None:
    CALLS.append(("open_path", str(path)))


def quit_program(executable: str) -> None:
    CALLS.append(("quit_program", executable))


def play_video(path: Path) -> None:
    CALLS.append(("play_video", str(path)))


def show_browser(profile: Path) -> bool:
    CALLS.append(("show_browser", str(profile)))
    return True


def reveal(path: Path) -> None:
    CALLS.append(("reveal", str(path)))


def open_url(url: str) -> None:
    CALLS.append(("open_url", url))


def on_open_url(handler) -> None:
    CALLS.append(("on_open_url", handler))


def notify(title: str, message: str) -> None:
    CALLS.append(("notify", title, message))


def alert(title: str, message: str) -> None:
    CALLS.append(("alert", title, message))


def choose_folder(prompt: str) -> Path | None:
    CALLS.append(("choose_folder", prompt))
    return None


def run_in_terminal(command: str) -> None:
    CALLS.append(("run_in_terminal", command))


def downloads_dir() -> Path:
    return Path.home() / "Downloads"


def cloud_dir() -> Path | None:
    return None


def capabilities() -> Capabilities:
    return Capabilities(background_jobs=True)  # Jobs werden nur simuliert; kein GoodNotes, keine Seitenbilder


def job_file(label: str) -> Path:
    base = os.environ.get("STUDYHUB_JOBS_DIR") or Path(tempfile.gettempdir()) / "studyhub-jobs"
    return Path(base) / f"{label}.plist"


def job_definition(label: str) -> dict | None:
    return _launchd.read(job_file(label))


def write_job(job: Job) -> None:
    CALLS.append(("write_job", job.label))
    _launchd.write(job_file(job.label), job)


def job_active(label: str) -> bool:
    return label in ACTIVE


def install_job(job: Job) -> None:
    write_job(job)
    reload_job(job.label)


def reload_job(label: str) -> None:
    CALLS.append(("reload_job", label))
    ACTIVE.add(label)


def pause_job(label: str) -> None:
    CALLS.append(("pause_job", label))
    ACTIVE.discard(label)


def remove_job(label: str) -> None:
    CALLS.append(("remove_job", label))
    ACTIVE.discard(label)
    job_file(label).unlink(missing_ok=True)
