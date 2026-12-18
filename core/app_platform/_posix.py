"""Sperren über flock (macOS und Linux); von macos.py und null.py genutzt."""

import fcntl
from pathlib import Path
from typing import IO


def try_lock(path: Path, mode: str) -> IO | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    file = open(path, mode, encoding="utf-8")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        return None
    return file


def lock(path: Path) -> IO:
    path.parent.mkdir(parents=True, exist_ok=True)
    file = open(path, "a", encoding="utf-8")
    try:
        fcntl.flock(file, fcntl.LOCK_EX)  # wartet, bis der andere Prozess fertig ist
    except BaseException:
        file.close()
        raise
    return file


def is_locked(path: Path) -> bool:
    if not path.exists():
        return False
    with open(path, "a", encoding="utf-8") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(file, fcntl.LOCK_UN)
        return False
