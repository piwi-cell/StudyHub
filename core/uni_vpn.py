"""Uni-VPN über den installierten Cisco Secure Client verbinden.

Die App bedient das Terminal-Programm „vpn“ des Clients und beantwortet nur bekannte Rückfragen: Gruppe,
Benutzername, Kennwort. Das Kennwort kommt aus dem Schlüsselbund und wird je Aufruf höchstens einmal
gesendet, damit eine falsche Angabe das Uni-Konto nicht sperrt. Jede andere Rückfrage (z. B. zu einem
Zertifikat) bricht ab und bleibt dem Menschen im Cisco-Client überlassen.
"""
import os
import re
import select
import subprocess
import time
from pathlib import Path

import keyring

import app_platform
import core

HOST = "vpn.uni-mannheim.de"
GROUP = "WebVPN-Split"  # nur Uni-Verkehr durch den Tunnel
CLI = Path("/opt/cisco/secureclient/bin/vpn")
GUI = "/Applications/Cisco/Cisco Secure Client.app/Contents/MacOS/Cisco Secure Client"
PASSWORD_ACCOUNT = "Uni-VPN"  # Schlüsselbund, nur bei eigenem WLAN-/VPN-Passwort; sonst gilt das ILIAS-Passwort
TIMEOUT = 60  # Sekunden für einen Verbindungsversuch
RETRY_AFTER = 10 * 60  # Mindestabstand zwischen automatischen Versuchen
ATTEMPT_FILE = core.APP_DIR / ".vpn-versuch"

# Der Client übersetzt seine Texte in die Systemsprache
STATE = re.compile(r"(?:state|status):[ \t]*([^\r\n]+)[\r\n]", re.I)
PROMPT = re.compile(r"(?:^|[\r\n])[ \t]*(group|gruppe|username|benutzername|password|kennwort|passwort):[ \t]*"
                    r"(?:\[[^\]\r\n]*\][ \t]*)?$", re.I)
CHOICE = re.compile(r"^[ \t]*(\d+)\)[ \t]*(\S.*?)[ \t]*$", re.M)
QUESTION = re.compile(r"\[y/n\][^\r\n]*$", re.I)
REJECTED = re.compile(r"login failed|anmeldung fehlgeschlagen", re.I)


class VPNError(Exception):
    """Verbindung nicht zustande gekommen; der Text ist für die Oberfläche."""


class NeedsAttention(VPNError):
    """Ohne Eingriff scheitert auch der nächste Versuch: automatisches Verbinden abschalten."""


def available() -> bool:
    return CLI.exists()


def _connected(text: str) -> bool:
    states = STATE.findall(text)
    return bool(states) and states[-1].strip().lower() in ("connected", "verbunden")


def connected() -> bool:
    if not available():
        return False
    try:
        done = subprocess.run([str(CLI), "state"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return _connected(done.stdout + "\n")


def password(config: dict) -> str | None:
    return keyring.get_password(core.KEYCHAIN_SERVICE, PASSWORD_ACCOUNT) or (
        keyring.get_password(core.KEYCHAIN_SERVICE, config["uni_id"]) if config["uni_id"] else None)


def _group_answer(text: str) -> str:
    choices = {name: number for number, name in CHOICE.findall(text.replace("\r", ""))}
    if GROUP not in choices:
        raise NeedsAttention(f"Die Gruppe {GROUP} fehlt in der Auswahl. Bitte einmal im Cisco-Client verbinden.")
    return choices[GROUP]


def _dialog(uni_id: str, secret: str) -> None:
    """Führt „vpn connect“ in einem Pseudo-Terminal. Die Ausgabe wird nie protokolliert."""
    import pty  # nur macOS/Linux
    import termios

    master, slave = pty.openpty()
    settings = termios.tcgetattr(slave)
    settings[3] &= ~termios.ECHO  # das Kennwort nicht zurückspiegeln
    termios.tcsetattr(slave, termios.TCSANOW, settings)
    try:
        process = subprocess.Popen([str(CLI), "connect", HOST], stdin=slave, stdout=slave, stderr=slave,
                                   start_new_session=True)
    except OSError:
        os.close(master)
        raise VPNError("Der Cisco-Client lässt sich nicht starten.") from None
    finally:
        os.close(slave)
    text, answered, sent, groups, done = "", 0, False, 0, False  # answered: bis hier ist die Ausgabe beantwortet
    deadline = time.monotonic() + TIMEOUT
    try:
        while time.monotonic() < deadline:
            if not select.select([master], [], [], 0.5)[0]:
                if process.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:  # Linux meldet das Ende des Terminals als Fehler
                break
            if not chunk:
                break
            text += chunk.decode("utf-8", "replace")
            fresh = text[answered:]
            if sent and REJECTED.search(fresh):
                raise NeedsAttention("Die Uni hat die VPN-Anmeldung abgelehnt. Passwort in den Einstellungen prüfen.")
            if _connected(fresh):
                done = True
                return
            if QUESTION.search(fresh):
                raise NeedsAttention("Der Cisco-Client hat eine Rückfrage. Bitte dort einmal selbst verbinden.")
            prompt = PROMPT.search(fresh)
            if not prompt:
                continue
            kind = prompt[1].lower()
            if kind in ("group", "gruppe"):
                groups += 1
                if groups > 3:
                    raise NeedsAttention("Der Cisco-Client nimmt die Gruppe nicht an. Bitte dort selbst verbinden.")
                answer = _group_answer(text)
            elif kind in ("username", "benutzername"):
                answer = uni_id
            elif sent:
                raise NeedsAttention("Die Uni hat die VPN-Anmeldung abgelehnt. Passwort in den Einstellungen prüfen.")
            else:
                answer, sent = secret, True
            answered = len(text)
            os.write(master, (answer + "\n").encode("utf-8"))
        else:
            raise VPNError("Der Uni-VPN antwortet nicht. Bitte später erneut versuchen.")
    finally:
        try:
            if done:
                process.wait(5)  # nach dem Verbinden beendet sich das Programm selbst
        except subprocess.TimeoutExpired:
            pass
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        os.close(master)


def connect(config: dict) -> None:
    """Verbindet, falls nötig. Wirft VPNError mit einem Text für die Oberfläche."""
    if not available():
        raise NeedsAttention("Der Cisco Secure Client ist nicht installiert.")
    if connected():
        return
    secret = password(config)
    if not config["uni_id"] or not secret:
        raise NeedsAttention("Bitte zuerst in den Einstellungen mit der Uni-ID anmelden.")
    if any(ord(char) < 32 for char in config["uni_id"] + secret):
        raise NeedsAttention("Uni-ID oder Passwort enthalten ungültige Zeichen.")
    lock = app_platform.try_lock(core.APP_DIR / ".vpn.lock")
    if lock is None:
        raise VPNError("Der Uni-VPN wird gerade schon verbunden.")
    with lock:
        app_platform.quit_program(GUI)  # solange dessen Fenster läuft, darf „vpn“ nicht verbinden
        _dialog(config["uni_id"], secret)
        if not connected():
            raise VPNError("Der Uni-VPN ist nicht verbunden. Bitte im Cisco-Client prüfen.")


def remember_result(error: VPNError | None) -> None:
    """Fehler für die Oberfläche merken; was einen Eingriff braucht, schaltet die Automatik ab."""
    def change(config: dict) -> None:
        config["vpn_fehler"] = str(error) if error else ""
        if isinstance(error, NeedsAttention):
            config["vpn_auto"] = False

    core.update_config(change)


def connect_automatically(config: dict) -> bool:
    """Für den Abgleich: nur wenn eingeschaltet und nicht zu oft. True, wenn der VPN danach steht."""
    if not config.get("vpn_auto") or not available():
        return False
    if ATTEMPT_FILE.exists() and time.time() - ATTEMPT_FILE.stat().st_mtime < RETRY_AFTER:
        return False
    ATTEMPT_FILE.touch()
    try:
        connect(config)
    except VPNError as error:
        remember_result(error)
        core.log(f"Uni-VPN: {error}")
        return False
    remember_result(None)
    core.log("Uni-VPN: automatisch verbunden")
    return True
