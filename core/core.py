"""Gemeinsame Pfade, Einstellungen, Zustand und Log von ILIAS-Sync."""

import copy
import json
import os
import sys
import tempfile
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import app_platform

# ILIAS_SYNC_HOME: eigener Datenordner, z. B. für Demo-Daten oder Tests
_HOME = os.environ.get("ILIAS_SYNC_HOME")
APP_DIR = Path(_HOME) if _HOME else Path.home() / "Library/Application Support/ILIAS-Sync"
CODE_DIR = Path(__file__).resolve().parent
# Die Mac-App startet PFERD mit ihrem eigenen Python, die Terminal-Installation mit ihrem venv
# launchd-Jobs (sync.py --scheduled) bekommen ILIAS_SYNC_PYTHON nicht mit: Gibt es das alte venv nicht,
# dann das Python, mit dem dieser Prozess läuft (das .venv der App aus der plist).
_LEGACY_PYTHON = APP_DIR / "venv/bin/python"
PYTHON = Path(os.environ.get("ILIAS_SYNC_PYTHON") or (_LEGACY_PYTHON if _LEGACY_PYTHON.exists() else sys.executable))
CONFIG_FILE = APP_DIR / "config.json"
STATE_FILE = APP_DIR / "state.json"
# PFERD arbeitet in diesem lokalen Spiegel, nie direkt im Zielordner: iCloud Drive und
# OneDrive lagern Dateien auf "nur online" aus, und Hintergrund-Jobs können solche
# Dateien nicht lesen. In den Zielordner wird nur kopiert.
MIRROR_DIR = APP_DIR / "Spiegel"
LOG_DIR = APP_DIR / "Logs" if _HOME else Path.home() / "Library/Logs"
LOG_FILE = LOG_DIR / "ILIAS-Sync.log"
PFERD_LOG = LOG_DIR / "ILIAS-Sync-pferd.log"
KEYCHAIN_SERVICE = "ILIAS-Sync"  # Konten: <Uni-ID>, "Uni-VPN", "Notion", "Telegram-Token", "Telegram-Chat"
ILIAS_URL = "https://ilias.uni-mannheim.de"
COURSES_URL = f"{ILIAS_URL}/ilias.php?baseClass=ilmembershipoverviewgui"

DEFAULT_CONFIG = {
    "uni_id": "",
    "target_dir": "",
    "interval_minutes": 30,
    "include_new_courses": True,
    # ILIAS-Titel -> {"name": Ordnername, "sync": bool, "url": ..., "group": bool}
    "courses": {},
    "goodnotes": False,
    "telegram": False,
    "notion": {},  # database_id, data_source_id, url, open_view, course_views
    "vpn_auto": False,  # Uni-VPN bei gesperrtem ILIAS selbst verbinden (uni_vpn.py)
    "vpn_fehler": "",
}
DEFAULT_STATE = {
    "published": {},  # relativer Pfad -> Änderungszeit der kopierten Fassung
    "crawl_failures": 0,
    "notion_files": {},
    "notion_failures": 0,
}


def load_json(path: Path, default: dict) -> dict:
    data = copy.deepcopy(default)
    if path.exists():
        data.update(json.loads(path.read_text(encoding="utf-8")))
    return data


# Sperren je Datei: flock gegen andere Prozesse (Hintergrund-Abgleich, App, MCP), ein RLock gegen andere
# Threads dieses Prozesses. flock allein reicht nicht: Zwei Öffnungen derselben Sperrdatei im selben Prozess
# blockieren sich gegenseitig, verschachtelte Aufrufe (locked → update_config) würden hängen bleiben.
_locks: dict[Path, tuple[threading.RLock, list]] = {}
_locks_guard = threading.Lock()


def _lock_file(path: Path) -> Path:
    return path.with_name(f".{path.name}.lock")  # versteckt: der Abgleich überspringt Punktdateien


@contextmanager
def locked(path: Path) -> Iterator[None]:
    """Exklusiver Zugriff auf eine JSON-Datei für einen ganzen Lese-Ändere-Schreib-Vorgang.
    Im selben Thread wiederholt betretbar. Wer mehrere Dateien sperrt, sperrt config vor state."""
    path = Path(path).absolute()
    with _locks_guard:
        thread_lock, held = _locks.setdefault(path, (threading.RLock(), []))
    with thread_lock:
        if held:  # dieser Thread hält die Sperre schon
            yield
            return
        held.append(app_platform.lock(_lock_file(path)))
        try:
            yield
        finally:
            held.pop().close()


def save_json(path: Path, data: dict) -> None:
    """Atomar speichern: eigene Zwischendatei je Schreibvorgang, dann umbenennen. Leser sehen immer
    die alte oder die neue Fassung, nie eine halb geschriebene. Sperrt nicht: Wer vorher gelesen hat,
    nimmt update_config, update_state, update_json oder locked()."""
    text = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.chmod(tmp, 0o644)  # mkstemp legt 0600 an; wie bisher write_text
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def update_json(path: Path, fields: dict) -> None:
    """Felder in einer kleinen JSON-Datei ergänzen (z. B. Fortschritt des Abgleichs)."""
    with locked(path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        save_json(path, {**data, **fields})


def load_config() -> dict:
    return load_json(CONFIG_FILE, DEFAULT_CONFIG)


def save_config(config: dict) -> None:
    save_json(CONFIG_FILE, config)


def update_config(change) -> dict:
    """Konfiguration frisch laden, mit change(config) ändern und speichern. Für den Abgleich: Er dauert Minuten,
    und seine Kopie vom Start würde überschreiben, was zwischendurch in der App geändert wurde."""
    with locked(CONFIG_FILE):
        config = load_config()
        change(config)
        save_config(config)
    return config


def load_state() -> dict:
    return load_json(STATE_FILE, DEFAULT_STATE)


def save_state(state: dict) -> None:
    save_json(STATE_FILE, state)


def update_state(change) -> dict:
    """Wie update_config, für state.json."""
    with locked(STATE_FILE):
        state = load_state()
        change(state)
        save_state(state)
    return state


def log(message: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}"
    print(line, flush=True)
    # im Terminal oder aus der Mac-App gestartet; launchd leitet die Ausgabe selbst ins Protokoll
    if sys.stdout.isatty() or os.environ.get("ILIAS_SYNC_APP"):
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as file:
            file.write(line + "\n")


def trim_log() -> None:
    if LOG_FILE.exists() and LOG_FILE.stat().st_size > 2_000_000:
        lines = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        LOG_FILE.write_text("\n".join(lines[-2000:]) + "\n", encoding="utf-8")


def nfc(text: str) -> str:
    """macOS speichert Dateinamen teils zerlegt (NFD); verglichen wird immer in NFC."""
    return unicodedata.normalize("NFC", text)


def moved_path(path: str, old: str, new: str) -> str | None:
    """Relativer Pfad nach dem Umbenennen des Ordners old in new; None, wenn er nicht darin liegt."""
    path, old, new = nfc(path), nfc(old), nfc(new)
    if path == old or path.startswith(old + "/"):
        return new + path[len(old):]
    return None
