"""Separater Mac-Prozess für den Austausch nach Ende der alten App."""

import ctypes
import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path


def exchange(current, other):
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    if rename(os.fsencode(current), os.fsencode(other), 2):
        raise OSError(ctypes.get_errno(), "Programmtausch fehlgeschlagen")


def swap_with_rollback(current, stage, activate, swap=exchange):
    swap(current, stage)
    try:
        activate()
    except Exception:
        swap(current, stage)
        raise


def wait_exit(pid):
    for _ in range(120):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.25)
    raise RuntimeError("StudyHub noch geöffnet")


def apply(work, build, pid):
    parent = work.parent
    app = parent / "app"
    stage = work / "next"
    bundle = Path.home() / "Applications/StudyHub.app"
    data = parent.parent / "ILIAS-Sync"
    if (
        parent != Path.home() / "Library/Application Support/StudyHub"
        or not (app / ".ilias-lerner-install").exists()
        or not bundle.exists()
        or (stage / "BUILD.txt").read_text().strip() != build
    ):
        raise RuntimeError("Installationspfad")
    wait_exit(pid)

    def activate():
        if (app / "uv.lock").read_bytes() != (stage / "uv.lock").read_bytes():
            subprocess.run(["/bin/bash", "scripts/setup.sh", "--app"], cwd=app, check=True, timeout=600)
        subprocess.run(
            [app / ".venv/bin/python", "-c", "import sys; sys.path.insert(0,'server'); import app; import webview"],
            cwd=app,
            check=True,
            timeout=60,
        )
        subprocess.run(["/usr/bin/open", bundle], check=True)
        for _ in range(90):
            if (parent / "ready").exists() and (parent / "ready").read_text().strip() == build:
                return
            time.sleep(0.5)
        raise RuntimeError("Start nicht bestätigt")

    try:
        with (data / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for name in (".tools", ".venv"):
                subprocess.run(["/bin/cp", "-cR", app / name, stage / name], check=True)
            (parent / "ready").unlink(missing_ok=True)
            swap_with_rollback(app, stage, activate)
            stage.rename(work / "previous")
            (parent / "update-result").write_text("StudyHub wurde aktualisiert.", encoding="utf-8")
    except Exception:
        (parent / "update-result").write_text("Update fehlgeschlagen. Bitte die Installation prüfen.", encoding="utf-8")
        subprocess.run(["/usr/bin/open", bundle], check=True)
        raise


if __name__ == "__main__":
    apply(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
