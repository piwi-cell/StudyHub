"""Menüleiste (menubar.py): Einträge und Aktionen ohne AppKit."""

import importlib.util

from conftest import ROOT

spec = importlib.util.spec_from_file_location("menubar", ROOT / "menubar.py")
menubar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(menubar)


def _titles(status):
    return [(e.title, e.action) for e in menubar.menu_entries(status) if e.action != "-"]


def test_entries_follow_the_status():
    assert _titles(None) == [("StudyHub startet …", None), ("Beenden", "quit")]
    ready = {"configured": True, "target_dir": "/Ziel", "last_sync": "2026-12-19 09:55 · abgeglichen, 2 neu"}
    assert _titles(ready) == [("Zuletzt: 2026-12-19 09:55 · abgeglichen, 2 neu", None), ("Jetzt abgleichen", "sync"),
                              ("Bibliotheksordner öffnen", "folder"), ("StudyHub öffnen", "open"),
                              ("Tour: Wo ist was?", "tour"), ("Einstellungen …", "settings"), ("Beenden", "quit")]
    running = _titles(ready | {"running": True, "progress": {"text": "3 von 8 Kursen fertig · 1:20"}})
    assert running[:2] == [("Abgleich läuft · 3 von 8 Kursen fertig · 1:20", None), ("Jetzt abgleichen", None)]
    assert _titles(ready | {"sync_error": "ILIAS nicht erreichbar"})[0][0].startswith("Abgleich fehlgeschlagen")
    assert _titles({"configured": False})[:2] == [("Zuletzt: noch kein Abgleich", None), ("Einrichten …", "setup")]
    assert ("Jetzt abgleichen", None) in _titles(ready | {"demo": True})  # Demo fragt ILIAS nie ab


def test_actions_use_the_api_and_open_urls():
    calls, opened, folders = [], [], []

    class FakeApi:
        def call(self, method, path):
            calls.append((method, path))
            return {"target_dir": "/Ziel"} if path == "/api/status" else {"started": True}

    handlers = menubar.actions(FakeApi(), opened.append, folders.append, "http://127.0.0.1:1/ui?t=x")
    for name in ("sync", "folder", "open", "settings", "setup", "tour"):
        handlers[name]()
    assert calls == [("POST", "/api/sync"), ("GET", "/api/status")] and folders == ["/Ziel"]
    assert opened == ["http://127.0.0.1:1/ui?t=x", "http://127.0.0.1:1/ui?t=x#/einstellungen",
                      "http://127.0.0.1:1/ui?t=x#/einrichtung", "http://127.0.0.1:1/ui?t=x#/tour"]


def test_api_returns_none_when_the_server_is_gone():
    assert menubar.Api(1, "token").call("GET", "/api/status") is None
