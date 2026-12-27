"""Windows: noch Gerüst (Phase 2 ruht). Der Import gelingt, damit die Module ohne fcntl und getuid laden;
jede echte Aktion meldet NotImplementedError."""

from pathlib import Path
from typing import IO

from .base import Capabilities, Job


def _todo(name: str):
    raise NotImplementedError(f"app_platform.{name} gibt es auf Windows noch nicht")


def try_lock(path: Path, mode: str) -> IO | None:
    _todo("try_lock")


def lock(path: Path) -> IO:
    _todo("lock")


def is_locked(path: Path) -> bool:
    _todo("is_locked")


def open_path(path: Path) -> None:
    _todo("open_path")


def quit_program(executable: str) -> None:
    _todo("quit_program")


def play_video(path: Path) -> None:
    _todo("play_video")


def show_browser(profile: Path) -> bool:
    _todo("show_browser")


def reveal(path: Path) -> None:
    _todo("reveal")


def open_url(url: str) -> None:
    _todo("open_url")


def on_open_url(handler) -> None:
    _todo("on_open_url")


def notify(title: str, message: str) -> None:
    _todo("notify")


def alert(title: str, message: str) -> None:
    _todo("alert")


def choose_folder(prompt: str) -> Path | None:
    _todo("choose_folder")


def run_in_terminal(command: str) -> None:
    _todo("run_in_terminal")


def downloads_dir() -> Path:
    return Path.home() / "Downloads"


def cloud_dir() -> Path | None:
    return None


def capabilities() -> Capabilities:
    return Capabilities()  # noch nichts; die Aufgabenplanung kommt mit Phase 2


def job_file(label: str) -> Path:
    _todo("job_file")


def job_definition(label: str) -> dict | None:
    return None


def write_job(job: Job) -> None:
    _todo("write_job")


def job_active(label: str) -> bool:
    return False


def install_job(job: Job) -> None:
    _todo("install_job")


def reload_job(label: str) -> None:
    _todo("reload_job")


def pause_job(label: str) -> None:
    _todo("pause_job")


def remove_job(label: str) -> None:
    _todo("remove_job")
