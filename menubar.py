"""StudyHub in der Menüleiste (macOS): ein Symbol mit Menü statt eines Fensters (Oberfläche „Nur Menüleiste“).

Der lokale Server läuft wie bei der App im selben Prozess; das Menü spricht ihn über die API an (Token wie das
Fenster), enthält also keine eigene Fachlogik. „StudyHub öffnen“ und „Einstellungen …“ zeigen die Oberfläche im
Standardbrowser. Der Abgleich im Hintergrund (launchd) läuft davon unabhängig weiter.

Aufbau: menu_entries() bestimmt die Einträge aus /api/status (reine Python-Logik, getestet unter Linux);
run() zeichnet sie mit AppKit (PyObjC) und läuft nur auf dem Mac.
"""

import json
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

POLL_SECONDS = 30  # so oft frischt das Menü seine Statuszeile auf


@dataclass(frozen=True)
class Entry:
    title: str
    action: str | None = None  # None: Textzeile ohne Klick; "-": Trennlinie


def menu_entries(status: dict | None) -> list[Entry]:
    """Einträge des Menüs; status ist /api/status oder None, wenn der Server (noch) nicht antwortet."""
    if status is None:
        return [Entry("StudyHub startet …"), Entry("-", "-"), Entry("Beenden", "quit")]
    if status.get("running"):
        progress = (status.get("progress") or {}).get("text")
        line = f"Abgleich läuft{' · ' + progress if progress else ' …'}"
    elif status.get("sync_error"):
        line = f"Abgleich fehlgeschlagen: {status['sync_error']}"
    else:
        line = f"Zuletzt: {status.get('last_sync') or 'noch kein Abgleich'}"
    entries = [Entry(line[:80])]
    if not status.get("configured"):
        entries.append(Entry("Einrichten …", "setup"))
    else:
        entries.append(Entry("Jetzt abgleichen", None if status.get("running") or status.get("demo") else "sync"))
        if status.get("target_dir"):
            entries.append(Entry("Bibliotheksordner öffnen", "folder"))
    return entries + [Entry("-", "-"), Entry("StudyHub öffnen", "open"), Entry("Tour: Wo ist was?", "tour"),
                      Entry("Einstellungen …", "settings"), Entry("-", "-"), Entry("Beenden", "quit")]


class Api:
    """Kleiner Zugang zum lokalen Server (nur 127.0.0.1, mit Sitzungs-Token)."""

    def __init__(self, port: int, token: str):
        self.base, self.token = f"http://127.0.0.1:{port}", token

    def call(self, method: str, path: str) -> dict | None:
        request = urllib.request.Request(self.base + path, method=method, headers={"x-app-token": self.token})
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return json.loads(answer.read().decode("utf-8"))
        except (OSError, ValueError):
            return None


def actions(api: Api, open_url: Callable[[str], None], open_folder: Callable[[str], None],
            ui_url: str) -> dict[str, Callable[[], None]]:
    """Was die Menüeinträge tun (ohne AppKit, damit testbar)."""

    def folder() -> None:
        status = api.call("GET", "/api/status") or {}
        if status.get("target_dir"):
            open_folder(status["target_dir"])

    return {
        "sync": lambda: api.call("POST", "/api/sync"),
        "folder": folder,
        "open": lambda: open_url(ui_url),
        "settings": lambda: open_url(ui_url + "#/einstellungen"),
        "setup": lambda: open_url(ui_url + "#/einrichtung"),
        "tour": lambda: open_url(ui_url + "#/tour"),
    }


def run(api: Api, handlers: dict[str, Callable[[], None]]) -> None:  # pragma: no cover
    """Menüleiste mit AppKit; kehrt erst beim Beenden zurück. Nur macOS."""
    import threading

    import objc
    from AppKit import (
        NSApplication,
        NSApplicationActivationPolicyAccessory,
        NSImage,
        NSMenu,
        NSMenuItem,
        NSStatusBar,
        NSVariableStatusItemLength,
    )
    from Foundation import NSObject, NSTimer
    from PyObjCTools import AppHelper

    class Controller(NSObject):
        def init(self):
            self = objc.super(Controller, self).init()
            self.status = None
            return self

        def refresh_(self, _timer) -> None:
            threading.Thread(target=self.fetch, daemon=True).start()  # HTTP nie im Hauptthread

        def fetch(self) -> None:
            status = api.call("GET", "/api/status")
            AppHelper.callAfter(self.draw, status)

        def draw(self, status) -> None:
            self.status = status
            menu = NSMenu.alloc().init()
            menu.setAutoenablesItems_(False)
            for entry in menu_entries(status):
                if entry.action == "-":
                    menu.addItem_(NSMenuItem.separatorItem())
                    continue
                key = "q" if entry.action == "quit" else ""
                item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(entry.title, "clicked:", key)
                item.setTarget_(self)
                item.setRepresentedObject_(entry.action or "")
                item.setEnabled_(entry.action is not None)
                menu.addItem_(item)
            status_item.setMenu_(menu)

        def clicked_(self, sender) -> None:
            action = sender.representedObject()
            if action == "quit":
                NSApplication.sharedApplication().terminate_(None)
                return
            handler = handlers.get(action)
            if handler:
                threading.Thread(target=handler, daemon=True).start()
                AppHelper.callLater(1.5, self.refresh_, None)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)  # kein Dock-Symbol, kein Fenster
    status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
    image = None  # SF Symbol (macOS 11+), passt sich hell/dunkel an
    if hasattr(NSImage, "imageWithSystemSymbolName_accessibilityDescription_"):
        image = NSImage.imageWithSystemSymbolName_accessibilityDescription_("books.vertical", "StudyHub")
    if image is not None:
        image.setTemplate_(True)
        status_item.button().setImage_(image)
    else:
        status_item.button().setTitle_("StudyHub")
    controller = Controller.alloc().init()
    controller.draw(None)
    controller.refresh_(None)
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        POLL_SECONDS, controller, "refresh:", None, True)
    AppHelper.runEventLoop()
