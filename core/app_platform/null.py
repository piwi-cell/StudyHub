"""Null-Backend für Linux und die Tests: öffnet und zeigt nichts, merkt sich aber jeden Aufruf in CALLS.

Sperren funktionieren echt (flock), weil die App sich darauf verlässt, dass nur ein Abgleich läuft.
"""

import os
from pathlib import Path

from ._posix import is_locked, try_lock

__all__ = ["CALLS", "alert", "choose_folder", "is_locked", "launchd_domain", "notify", "open_path", "open_url",
           "reveal", "run_in_terminal", "try_lock"]

CALLS: list[tuple] = []  # (Funktion, Argumente …), z. B. ("reveal", "/pfad/datei.pdf")


def open_path(path: Path) -> None:
    CALLS.append(("open_path", str(path)))


def reveal(path: Path) -> None:
    CALLS.append(("reveal", str(path)))


def open_url(url: str) -> None:
    CALLS.append(("open_url", url))


def notify(title: str, message: str) -> None:
    CALLS.append(("notify", title, message))


def alert(title: str, message: str) -> None:
    CALLS.append(("alert", title, message))


def choose_folder(prompt: str) -> Path | None:
    CALLS.append(("choose_folder", prompt))
    return None


def run_in_terminal(command: str) -> None:
    CALLS.append(("run_in_terminal", command))


def launchd_domain() -> str:
    return f"gui/{os.getuid()}" if hasattr(os, "getuid") else ""
