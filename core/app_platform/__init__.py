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

from .base import Capabilities, Job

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


def lock(path: Path) -> IO:
    """Exklusive Sperre, wartet, bis ein anderer Prozess sie freigibt. Freigegeben wird sie mit dem Schließen
    der zurückgegebenen Datei (oder am Prozessende, auch nach einem Absturz)."""
    return backend.lock(Path(path))


def is_locked(path: Path) -> bool:
    """Hält gerade ein anderer Prozess die Sperre auf dieser Datei? (Fehlt die Datei, nein.)"""
    return backend.is_locked(Path(path))


# --- Dateien, Ordner, Adressen öffnen -----------------------------------------


def open_path(path: Path) -> None:
    """Datei oder Ordner mit der Standard-App öffnen (Finder, Vorschau …)."""
    backend.open_path(Path(path))


def quit_program(executable: str) -> None:
    """Läuft dieses Programm (voller Pfad), beenden und kurz darauf warten."""
    backend.quit_program(executable)


def play_video(path: Path) -> None:
    """Video im Player des Systems öffnen (macOS: QuickTime Player, sonst die Standard-App)."""
    backend.play_video(Path(path))


def show_browser(profile: Path) -> bool:
    """Fenster des Chrome mit diesem Profilordner nach vorn holen; False, wenn keines läuft oder es nicht geht."""
    return backend.show_browser(Path(profile))


def reveal(path: Path) -> None:
    """Datei im Dateimanager zeigen und auswählen."""
    backend.reveal(Path(path))


def open_url(url: str) -> None:
    """Adresse im Standardbrowser öffnen."""
    backend.open_url(url)


def on_open_url(handler) -> None:
    """handler(url) aufrufen, wenn das System eine Adresse eines eigenen Schemas (studyhub://…) an die App gibt,
    z. B. beim Klick auf eine Videokarte im PDF. Muss vor dem Start der Ereignisschleife (webview.start) stehen."""
    backend.on_open_url(handler)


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


# --- Orte und Fähigkeiten ------------------------------------------------------


def downloads_dir() -> Path:
    """Download-Ordner des Nutzers (Exporte landen hier, weil das App-Fenster keine Browser-Downloads kennt)."""
    return backend.downloads_dir()


def cloud_dir() -> Path | None:
    """Ordner, den auch Tablet und Telefon sehen (macOS: iCloud Drive); None, wenn es ihn nicht gibt."""
    return backend.cloud_dir()


def capabilities() -> Capabilities:
    """Was diese Plattform kann (Bausteine: requires; Oberfläche: Funktionen ausblenden)."""
    return backend.capabilities()


# --- Hintergrund-Jobs ---------------------------------------------------------
# Gemeinsamer Planer für den Abgleich (core/schedule.py) und die Bibliotheks-Messung
# (server/features/libraries/logic.py).
# Die Module entscheiden, wann ein Job neu geschrieben oder geladen wird; hier steht nur, wie.


def job_file(label: str) -> Path:
    """Wo die Job-Definition liegt (macOS: ~/Library/LaunchAgents/<label>.plist)."""
    return backend.job_file(label)


def job_installed(label: str) -> bool:
    return job_file(label).exists()


def job_definition(label: str) -> dict | None:
    """Gespeicherte Definition, wie das System sie liest; None, wenn sie fehlt oder kaputt ist."""
    return backend.job_definition(label)


def job_current(job: Job) -> bool:
    """Ist genau diese Definition gespeichert? (Sonst nach einem Update oder Umzug neu schreiben.)"""
    from ._launchd import to_plist

    return backend.job_definition(job.label) == to_plist(job)


def write_job(job: Job) -> None:
    """Definition schreiben, ohne den Job zu laden oder anzuhalten."""
    backend.write_job(job)


def install_job(job: Job) -> None:
    """Schreiben, einschalten und sofort laden (bleibt über Neustarts aktiv)."""
    backend.install_job(job)


def reload_job(label: str) -> None:
    """Geänderte Definition laden (aus- und wieder einhängen)."""
    backend.reload_job(label)


def job_active(label: str) -> bool:
    """Ist der Job gerade geladen?"""
    return backend.job_active(label)


def pause_job(label: str) -> None:
    """Anhalten; bleibt auch nach einem Neustart aus, die Definition bleibt liegen."""
    backend.pause_job(label)


def remove_job(label: str) -> None:
    """Anhalten und Definition löschen."""
    backend.remove_job(label)
