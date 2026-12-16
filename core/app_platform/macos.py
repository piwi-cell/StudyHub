"""macOS: das bisherige Verhalten der App, unverändert hierher verschoben (open, osascript, flock, launchd)."""

import os
import subprocess
from pathlib import Path

from ._posix import is_locked, try_lock

__all__ = ["alert", "choose_folder", "is_locked", "launchd_domain", "notify", "open_path", "open_url", "reveal",
           "run_in_terminal", "try_lock"]


def _osascript(lines: list[str], *argv: str, capture: bool = False) -> subprocess.CompletedProcess:
    """AppleScript ausführen; Texte gehen als Argumente mit, nie in den Quelltext des Skripts."""
    args = [part for line in lines for part in ("-e", line)]
    return subprocess.run(["osascript", *args, *argv], check=False, capture_output=capture, text=True)


def open_path(path: Path) -> None:
    subprocess.run(["open", str(path)], check=False)


def reveal(path: Path) -> None:
    subprocess.run(["open", "-R", str(path)], check=False)


def open_url(url: str) -> None:
    subprocess.run(["open", url], check=False)


def notify(title: str, message: str) -> None:
    _osascript(["on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run"],
               title, message, capture=True)


def alert(title: str, message: str) -> None:
    _osascript(["on run argv", "display alert (item 1 of argv) message (item 2 of argv)", "end run"], title, message)


def choose_folder(prompt: str) -> Path | None:
    result = _osascript(["on run argv", "POSIX path of (choose folder with prompt (item 1 of argv))", "end run"],
                        prompt, capture=True)
    picked = result.stdout.strip()
    return Path(picked) if picked else None


def run_in_terminal(command: str) -> None:
    _osascript(["on run argv", 'tell application "Terminal" to do script (item 1 of argv)',
                'tell application "Terminal" to activate', "end run"], command)


def launchd_domain() -> str:
    return f"gui/{os.getuid()}"
