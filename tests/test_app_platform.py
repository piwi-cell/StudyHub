"""Plattformschicht (core/app_platform): Auswahl des Backends, Sperren, Null-Backend, macOS-Befehle."""

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

import app_platform
from app_platform import macos


def test_tests_use_null_backend():
    assert app_platform.NAME == "null"


def test_lock_is_exclusive_and_released_on_close(tmp_path):
    path = tmp_path / "unter/.lock"
    first = app_platform.try_lock(path, "w")
    assert first is not None and path.exists()
    assert app_platform.try_lock(path) is None
    assert app_platform.is_locked(path)
    first.close()
    assert not app_platform.is_locked(path)
    assert not app_platform.is_locked(tmp_path / "fehlt")


def test_blocking_lock_excludes_others_until_closed(tmp_path):
    path = tmp_path / "neu/.config.json.lock"
    held = app_platform.lock(path)
    assert app_platform.try_lock(path) is None
    held.close()
    again = app_platform.try_lock(path)
    assert again is not None
    again.close()


def test_append_mode_keeps_content(tmp_path):
    path = tmp_path / ".app.lock"
    path.write_text("4711 99\n", encoding="utf-8")
    lock = app_platform.try_lock(path, "a")
    assert path.read_text(encoding="utf-8") == "4711 99\n"
    lock.close()


def test_null_backend_records_calls(tmp_path, platform_calls):
    app_platform.reveal(tmp_path / "a.pdf")
    app_platform.open_url("https://example.org")
    app_platform.notify("Titel", "Text")
    assert app_platform.choose_folder("Ordner?") is None
    assert platform_calls == [("reveal", str(tmp_path / "a.pdf")), ("open_url", "https://example.org"),
                              ("notify", "Titel", "Text"), ("choose_folder", "Ordner?")]


def test_macos_backend_builds_the_same_commands_as_before(monkeypatch, tmp_path):
    """Befehle wie vor der Plattformschicht; Texte gehen als Argumente an osascript, nicht in den Skripttext."""
    calls = []
    monkeypatch.setattr(macos.subprocess, "run",
                        lambda args, **_: calls.append(args) or subprocess.CompletedProcess(args, 0, "/Users/x/\n", ""))
    macos.reveal(tmp_path / "a.pdf")
    macos.open_path(tmp_path)
    macos.open_url("https://t.me/bot")
    assert calls[:3] == [["open", "-R", str(tmp_path / "a.pdf")], ["open", str(tmp_path)], ["open", "https://t.me/bot"]]
    macos.alert("StudyHub", 'Text mit "Anführungszeichen"')
    assert calls[3][0] == "osascript" and calls[3][-2:] == ["StudyHub", 'Text mit "Anführungszeichen"']
    assert str(macos.choose_folder("Zielordner")) == "/Users/x"
    macos.run_in_terminal("'/opt/claude' auth login")
    assert calls[-1][-1] == "'/opt/claude' auth login"


def test_windows_backend_imports_without_fcntl(monkeypatch):
    """Importblocker für Windows: das Backend lädt ohne fcntl und getuid."""
    monkeypatch.setitem(sys.modules, "fcntl", None)
    windows = importlib.import_module("app_platform.windows")
    assert windows.job_active("x") is False and not any(windows.capabilities().as_dict().values())


@pytest.mark.parametrize("interval", [30, 60])
def test_schedule_plist_bytes_unchanged(interval):
    """Der Planer schreibt dieselbe Plist wie vor der Plattformschicht (sonst lädt launchd bei jedem Update neu)."""
    import plistlib

    import core
    import schedule
    from app_platform import _launchd

    minutes = [0, 30] if interval == 30 else [0]
    old = {
        "Label": schedule.LABEL,
        "ProgramArguments": [str(core.PYTHON), str(core.CODE_DIR / "sync.py"), "--scheduled"],
        "StartCalendarInterval": [{"Hour": hour, "Minute": minute}
                                  for hour in range(schedule.FIRST_HOUR, schedule.LAST_HOUR + 1) for minute in minutes],
        "RunAtLoad": True,
        "ProcessType": "Background",
        "StandardOutPath": str(core.LOG_FILE),
        "StandardErrorPath": str(core.LOG_FILE),
    }
    assert plistlib.dumps(_launchd.to_plist(schedule._job(interval))) == plistlib.dumps(old)


def test_libraries_plist_bytes_unchanged():
    import plistlib

    import core
    from app_platform import _launchd
    from features.libraries import logic as libraries

    old = {
        "Label": libraries.LABEL,
        "ProgramArguments": [str(core.PYTHON), str(Path(libraries.__file__).resolve()), "--sample"],
        "StartInterval": libraries.INTERVAL,
        "RunAtLoad": True,
        "ProcessType": "Background",
        "StandardOutPath": str(core.LOG_FILE),
        "StandardErrorPath": str(core.LOG_FILE),
    }
    assert plistlib.dumps(_launchd.to_plist(libraries._job())) == plistlib.dumps(old)


def test_null_scheduler_installs_pauses_and_removes(platform_calls):
    import app_platform

    job = app_platform.Job("de.test.job", ("/bin/true",), Path(os.environ["STUDYHUB_JOBS_DIR"]) / "log.txt",
                           every_seconds=60)
    app_platform.install_job(job)
    assert app_platform.job_installed(job.label) and app_platform.job_active(job.label)
    assert app_platform.job_current(job)
    app_platform.pause_job(job.label)
    assert app_platform.job_installed(job.label) and not app_platform.job_active(job.label)
    app_platform.remove_job(job.label)
    assert not app_platform.job_installed(job.label) and app_platform.job_definition(job.label) is None


def test_macos_job_commands_match_previous_launchctl_calls(monkeypatch, tmp_path):
    """Gleiche launchctl-Reihenfolge wie vorher in schedule.py (Start, Anhalten, Entfernen)."""
    calls = []
    monkeypatch.setattr(macos, "AGENTS_DIR", tmp_path)
    monkeypatch.setattr(macos, "_domain", lambda: "gui/501")
    monkeypatch.setattr(macos.subprocess, "run",
                        lambda args, **_: calls.append(args[1:]) or subprocess.CompletedProcess(args, 0))
    job = app_platform.Job("de.test.job", ("/bin/true",), tmp_path / "log.txt", every_seconds=60)
    macos.install_job(job)
    assert (tmp_path / "de.test.job.plist").exists()
    macos.pause_job(job.label)
    macos.remove_job(job.label)
    assert not (tmp_path / "de.test.job.plist").exists()
    plist = str(tmp_path / "de.test.job.plist")
    assert calls == [
        ["enable", "gui/501/de.test.job"], ["bootout", "gui/501/de.test.job"], ["bootstrap", "gui/501", plist],
        ["bootout", "gui/501/de.test.job"], ["disable", "gui/501/de.test.job"],
        ["bootout", "gui/501/de.test.job"], ["enable", "gui/501/de.test.job"],
    ]


def test_on_open_url_is_part_of_every_backend(platform_calls):
    import app_platform
    from app_platform import macos, null, windows

    for backend in (macos, null, windows):
        assert callable(getattr(backend, "on_open_url", None))
    handler = print
    app_platform.on_open_url(handler)
    assert platform_calls[-1] == ("on_open_url", handler)
