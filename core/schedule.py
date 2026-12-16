"""Automatischer Abgleich über launchd: von 6 bis 23 Uhr alle 30 oder 60 Minuten und beim Anmelden."""

import app_platform
from core import CODE_DIR, LOG_FILE, PYTHON

LABEL = "local.ilias-sync"
FIRST_HOUR, LAST_HOUR = 6, 22  # letzter Start 22:30; sync.py hält zusätzlich 23–6 Uhr Ruhe


def is_active() -> bool:
    return app_platform.job_active(LABEL)


def _job(interval_minutes: int) -> app_platform.Job:
    minutes = [0, 30] if interval_minutes == 30 else [0]
    return app_platform.Job(
        label=LABEL,
        program=(str(PYTHON), str(CODE_DIR / "sync.py"), "--scheduled"),
        log_file=LOG_FILE,
        at_times=tuple((hour, minute) for hour in range(FIRST_HOUR, LAST_HOUR + 1) for minute in minutes),
    )


def start(interval_minutes: int) -> None:
    """Schreibt den Job neu und aktiviert ihn (bleibt über Neustarts aktiv). Gleicht sofort einmal ab."""
    app_platform.install_job(_job(interval_minutes))


def refresh(interval_minutes: int) -> bool:
    """Job der App an diese Installation anpassen (Pfade nach einem Update oder Umzug), ohne ihn ein- oder
    auszuschalten. Ein Job der Terminal-Version (…/app/sync.py) bleibt unangetastet. True, wenn neu geschrieben."""
    current = app_platform.job_definition(LABEL)
    if current is None:
        return False
    arguments = current.get("ProgramArguments") or []
    job = _job(interval_minutes)
    if len(arguments) < 2 or not str(arguments[1]).endswith("core/sync.py") or app_platform.job_current(job):
        return False
    active = is_active()
    app_platform.write_job(job)
    if active:  # angehaltene Jobs bleiben angehalten
        app_platform.reload_job(LABEL)
    return True


def stop() -> None:
    """Hält den Abgleich an; bleibt auch nach einem Neustart aus."""
    app_platform.pause_job(LABEL)


def remove() -> None:
    app_platform.remove_job(LABEL)  # vergisst auch ein früheres "stop"
