"""Private, signierte Mac-Updates. Keine Download-URL oder Befehle aus dem Frontend."""

import base64
import errno
import hashlib
import json
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import keyring
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import app_platform
import core
import update_auth

ROOT = Path(__file__).resolve().parents[1]
FOLDER = Path.home() / "Library/Application Support/StudyHub"
FILE = "1TjEcQMobUw569ZOo8GktFPp0E-rYaUpp"
API = "https://www.googleapis.com/drive/v3/files/" + FILE
PUBLIC = "345ddf3f489f6d613a9236f7fb9ae636ba834c5a7cc4b4f2e7227530939353a0"
PREF = core.APP_DIR / "updates.json"
LIMIT = 128 * 1024 * 1024
mutex = threading.Lock()
latest = {}
message = ""
notice = ""
restart = None
busy = None
startup = True
connected = False


def installed():
    return (
        app_platform.NAME == "macos"
        and ROOT == FOLDER / "app"
        and (ROOT / ".ilias-lerner-install").is_file()
        and core.APP_DIR == Path.home() / "Library/Application Support/ILIAS-Sync"
    )


def sequence():
    file = ROOT / "SEQUENCE.txt"
    return int(file.read_text().strip()) if file.exists() else 31


def active_exam():
    file = core.APP_DIR / "reader/probeklausuren.json"
    if not file.exists():
        return False
    if any(app_platform.is_locked(lock) for lock in file.parent.glob(".auswertung-*.lock")):
        return True
    attempts = json.loads(file.read_text(encoding="utf-8"))
    return any(not a.get("abgegeben") and ((a.get("ende") or 0) > time.time() or (a.get("papier") or {}).get("start"))
               for a in attempts.values())


def verify(meta):
    if meta["id"] != FILE or meta["trashed"] or meta["name"] != "StudyHub-Startpaket.zip":
        raise ValueError("Datei")
    props = meta["properties"]
    fields = {k: props[k] for k in ("build", "sequence", "version", "news", "checksum")}
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC)).verify(
        base64.b64decode(props["signature"], validate=True), json.dumps(fields, sort_keys=True).encode()
    )
    if (
        fields["checksum"] != meta["sha256Checksum"]
        or not re.fullmatch("[0-9a-f]{40}", fields["build"])
        or fields["version"] != f"1.2.{int(fields['sequence']) - 31}"
    ):
        raise ValueError("Version")
    return fields


def access():
    refresh = keyring.get_password(update_auth.SERVICE, "drive")
    return update_auth.exchange(refresh=refresh)["access"] if refresh else None


def allowed(token):
    try:
        meta = fetch(token)
        return (
            meta["id"] == FILE
            and meta["name"] == "StudyHub-Startpaket.zip"
            and not meta["trashed"]
            and meta["capabilities"]["canDownload"]
        )
    except urllib.error.HTTPError as error:
        if error.code not in (403, 404):
            raise
        return False


def fetch(token, download=False):
    query = "?alt=media" if download else "?fields=id,name,trashed,properties,sha256Checksum,capabilities(canDownload)"
    req = urllib.request.Request(API + query, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=90 if download else 20) as res:
        if not download:
            return json.load(res)
        data = res.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Größe")
        return data


def state():
    pref = core.load_json(PREF, {})
    return dict(
        enabled=installed(),
        connected=connected,
        version=f"1.2.{sequence() - 31}",
        auto=pref.get("auto", False),
        later=pref.get("later") == latest.get("build"),
        update=latest or None,  # nie {}: das wäre in JavaScript wahr und die Karte böte ein leeres Update an
        message=message,
        notice=notice,
        running=mutex.locked(),
    )


def reason(error):
    """Grund eines Abbruchs in Alltagssprache, ohne Adressen oder Zugangsdaten."""
    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 403, 404):
            return "Google Drive verweigert den Zugriff. Prüfe die Google-Verbindung in den Einstellungen."
        return f"Google Drive antwortet mit Fehler {error.code}. Bitte später noch einmal versuchen."
    if isinstance(error, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return "Keine Verbindung zu Google Drive. Prüfe das Internet und versuche es noch einmal."
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return "Auf dem Mac ist zu wenig Speicherplatz frei."
    if isinstance(error, (ValueError, KeyError, InvalidSignature, zipfile.BadZipFile)):
        return "Das geladene Paket hat die Prüfung nicht bestanden. Bitte später noch einmal versuchen."
    return "Das Paket ließ sich nicht vorbereiten. Details stehen im Protokoll."


def log_failure(label, error):
    """Eigene Prüfungen nennen ihren Namen, alles andere nur Art und Code (Texte könnten Adressen enthalten)."""
    detail = error.code if isinstance(error, urllib.error.HTTPError) else ""
    if type(error) is ValueError and str(error) in ("Datei", "Version", "Größe", "Prüfsumme", "Paket"):
        detail = str(error)
    core.log(f"{label}: {type(error).__name__} {detail}".rstrip())


def failed_update():
    """Meldung nach einem zurückgenommenen Update: Der Helfer startet die alte Fassung sofort wieder."""
    file = FOLDER / "update-result"
    try:
        fresh = time.time() - file.stat().st_mtime < 600
        failed = file.read_text(encoding="utf-8").startswith("Update fehlgeschlagen")
        file.unlink()
    except OSError:
        return ""
    if not (fresh and failed):
        return ""
    return f"Das Update ist fehlgeschlagen. Installiert ist weiterhin Version 1.2.{sequence() - 31}."


def check(automatic=False, connect=False):
    global latest, message, startup, connected
    if not installed() or not mutex.acquire(False):
        return state()
    try:
        if connect and not update_auth.connect(FILE, allowed):
            message = "Verbindung abgebrochen. Prüfe Einladung und Google-Konto."
            return dict(state(), running=False)
        token = access()
        connected = bool(token)
        if not token:
            latest = {}
            message = "Für Updates einmalig mit dem eingeladenen Google-Konto verbinden."
            return dict(state(), running=False)
        meta = fetch(token)
        if not meta.get("properties", {}).get("signature"):
            message = "Noch kein signiertes Update veröffentlicht."
            latest = {}
        else:
            fields = verify(meta)
            latest = fields if int(fields["sequence"]) > sequence() else {}
            message = "" if latest else "StudyHub ist aktuell."
        if automatic and startup and latest and state()["auto"] and not state()["later"]:
            install(token, latest)
    except Exception as error:
        latest = {}
        message = "Updateprüfung fehlgeschlagen. Prüfe Internet und Drive-Freigabe."
        log_failure("Updateprüfung", error)
    finally:
        startup = False
        mutex.release()
    return state()


def install(token, fields):
    global message
    if not restart or not busy or busy() or active_exam():
        message = "Bitte zuerst den Abgleich oder die laufende Klausur beenden."
        return
    data = fetch(token, True)
    if hashlib.sha256(data).hexdigest() != fields["checksum"]:
        raise ValueError("Prüfsumme")
    with tempfile.TemporaryDirectory(dir=FOLDER) as temp:
        path = Path(temp)
        app_platform.backend.prepare_update(path, data, fields)
        if busy() or active_exam():
            message = "Update verschoben. Ein Abgleich oder eine Klausur läuft."
            return
        app_platform.backend.launch_update(path, fields["build"])
    message = "Geprüft. StudyHub startet neu …"
    restart()


def action(kind, build=""):
    global message, notice
    global connected, latest
    if not installed():
        return {"enabled": False}
    if kind == "start" and (ROOT / "BUILD.txt").exists():
        # Erst nach dem Laden der Live-Daten bestätigt die Oberfläche den Neustart.
        (FOLDER / "ready").write_text((ROOT / "BUILD.txt").read_text(encoding="utf-8"), encoding="utf-8")
    # notice hält die Karte auch ohne Update auf der Startseite; jede weitere Aktion räumt sie ab.
    notice = failed_update() if kind == "start" else ""
    if kind == "connect":
        return check(connect=True)
    if kind == "disconnect" and mutex.acquire(False):
        try:
            if keyring.get_password(update_auth.SERVICE, "drive"):
                keyring.delete_password(update_auth.SERVICE, "drive")
            latest = {}
            connected = False
            message = "Google-Verbindung auf diesem Mac entfernt."
        finally:
            mutex.release()
    if kind in ("check", "start"):
        return check(kind == "start")
    if kind in ("on", "off", "later"):
        with core.locked(PREF):
            pref = core.load_json(PREF, {})
            if kind == "later":
                pref["later"] = build
            else:
                pref.update(auto=kind == "on", later=None)
            core.save_json(PREF, pref)
    elif kind == "install" and mutex.acquire(False):
        try:
            token = access()
            if not token:
                connected = False
                latest = {}
                notice = message = "Die Google-Verbindung fehlt. Verbinde sie in den Einstellungen unter Softwareupdate."
                return dict(state(), running=False)
            fields = verify(fetch(token))
            if int(fields["sequence"]) <= sequence():
                latest = {}
                notice = message = "StudyHub ist aktuell."
            elif fields != latest or build != fields["build"]:
                # Seit der letzten Prüfung ist eine neuere Fassung erschienen: erst zeigen, dann installieren.
                latest = fields
                message = f"Inzwischen gibt es Version {fields['version']}. Zum Installieren noch einmal klicken."
            else:
                install(token, fields)
        except Exception as error:
            message = "Installation abgebrochen. " + reason(error)
            log_failure("App-Update", error)
        finally:
            mutex.release()
    return state()
