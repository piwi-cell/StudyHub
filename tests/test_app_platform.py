"""Plattformschicht (core/app_platform): Auswahl des Backends, Sperren, Null-Backend, macOS-Befehle."""

import importlib
import subprocess
import sys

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
    assert windows.launchd_domain() == ""
