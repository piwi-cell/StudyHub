"""Plattformschicht: alles, was vom Betriebssystem abhängt, steht hinter dieser Schnittstelle.

Das Backend wählt sys.platform: macOS (heutiges Verhalten), Windows (noch Gerüst), sonst das
Null-Backend (Linux/CI). STUDYHUB_PLATFORM=null erzwingt das Null-Backend, z. B. in den Tests,
damit sie auf dem Mac weder Finder noch Mitteilungen öffnen.

Der Ordner heißt app_platform, nicht platform: core/ liegt auf sys.path und würde sonst das
Standardmodul platform verdecken. Dieses Paket importiert core nicht, damit main.py es vor core laden kann.
"""

import os
import sys
from pathlib import Path
from typing import IO

NAME = os.environ.get("STUDYHUB_PLATFORM") or {"darwin": "macos", "win32": "windows"}.get(sys.platform, "null")

if NAME == "macos":
    from . import macos as backend
elif NAME == "windows":
    from . import windows as backend
else:
    from . import null as backend


# --- Sperren ------------------------------------------------------------------


def try_lock(path: Path, mode: str = "a") -> IO | None:
    """Exklusive Sperre ohne Warten. Die offene Datei hält die Sperre, bis sie geschlossen wird oder der
    Prozess endet; None, wenn ein anderer Prozess sie hält. mode "w" leert die Datei, "a" lässt sie stehen."""
    return backend.try_lock(Path(path), mode)


def is_locked(path: Path) -> bool:
    """Hält gerade ein anderer Prozess die Sperre auf dieser Datei? (Fehlt die Datei, nein.)"""
    return backend.is_locked(Path(path))


# --- Dateien, Ordner, Adressen öffnen -----------------------------------------


def open_path(path: Path) -> None:
    """Datei oder Ordner mit der Standard-App öffnen (Finder, Vorschau …)."""
    backend.open_path(Path(path))


def reveal(path: Path) -> None:
    """Datei im Dateimanager zeigen und auswählen."""
    backend.reveal(Path(path))


def open_url(url: str) -> None:
    """Adresse im Standardbrowser öffnen."""
    backend.open_url(url)


# --- Dialoge und Mitteilungen -------------------------------------------------


def notify(title: str, message: str) -> None:
    """Mitteilung des Systems (rechts oben); schlägt still fehl."""
    backend.notify(title, message)


def alert(title: str, message: str) -> None:
    """Modaler Hinweis mit OK-Knopf, auch ohne Fenster der App (z. B. beim Start per Doppelklick)."""
    backend.alert(title, message)


def choose_folder(prompt: str) -> Path | None:
    """Ordnerauswahl des Systems; None bei Abbruch."""
    return backend.choose_folder(prompt)


def run_in_terminal(command: str) -> None:
    """Befehl in einem neuen Terminalfenster ausführen (z. B. eine Anmeldung, die den Browser öffnet)."""
    backend.run_in_terminal(command)


# --- Hintergrund-Jobs ---------------------------------------------------------


def launchd_domain() -> str:
    """launchd-Domäne des angemeldeten Nutzers („gui/<uid>“); leer, wo es kein launchd gibt.
    Übergang: Der gemeinsame Planer (Plattformplan Schritt 2) ersetzt die launchd-Aufrufe in
    core/schedule.py und server/libraries.py."""
    return backend.launchd_domain()
