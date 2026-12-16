"""launchd-Agents als Plist (macOS). Das Format ist bytegleich mit den Jobs vor der Plattformschicht,
sonst schriebe refresh() nach dem Update jeden Job neu."""

import plistlib
from pathlib import Path

from .base import Job


def to_plist(job: Job) -> dict:
    data = {"Label": job.label, "ProgramArguments": list(job.program)}
    if job.every_seconds is not None:
        data["StartInterval"] = job.every_seconds
    if job.at_times:
        data["StartCalendarInterval"] = [{"Hour": hour, "Minute": minute} for hour, minute in job.at_times]
    data |= {"RunAtLoad": job.run_at_load, "ProcessType": "Background",
             "StandardOutPath": str(job.log_file), "StandardErrorPath": str(job.log_file)}
    return data


def read(path: Path) -> dict | None:
    try:
        return plistlib.loads(path.read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None


def write(path: Path, job: Job) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    job.log_file.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        plistlib.dump(to_plist(job), file)
