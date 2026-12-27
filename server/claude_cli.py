"""Claude über das Claude-Abo: Claude Code im headless-Modus (`claude -p`), ohne API-Key.

Aufruf laut code.claude.com/docs/en/headless und /cli-reference:
- `--output-format json` liefert `result` (Text), `structured_output` (mit `--json-schema`), `is_error`,
  `total_cost_usd`, `usage`, `session_id`.
- Kein `--bare`: bare liest die Abo-Anmeldung (OAuth/Schlüsselbund) nicht.
- Stattdessen abgeschottet: eigener Arbeitsordner, keine MCP-Server (`--strict-mcp-config`), keine Skills
  (`--disable-slash-commands`), eigene System-Anweisung, nur ausdrücklich erlaubte Werkzeuge (`--tools`),
  alles andere wird ohne Rückfrage abgelehnt (`--permission-mode dontAsk`), keine gespeicherte Sitzung.
- Anmeldung: `claude auth status` (JSON, Exit 0 = angemeldet), `claude auth login` öffnet den Browser.
  `auth status` meldet auch eine abgelaufene Anmeldung als angemeldet (am Mac beobachtet 16.12.2026: erst der
  Aufruf antwortet „Login expired“). Deshalb merkt sich run() eine abgelaufene Anmeldung in EXPIRED_FILE;
  status() meldet dann „abgelaufen“, bis ein Aufruf wieder gelingt (Probe bei status(refresh=True)).
- Umgebung: Variablen einer umgebenden Claude-Code-Sitzung (CLAUDECODE, CLAUDE_CODE_*, ANTHROPIC_*) werden
  nicht weitergegeben, sonst nutzt `claude` deren Anmeldung bzw. Endpunkt statt des Abos.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import app_platform
import core

WORK_DIR = core.APP_DIR / "KI" / "claude-arbeitsordner"  # leer: keine CLAUDE.md, keine Projekt-Hooks
TIMEOUT = 900  # Sekunden; Kurs-Skills über viele Dokumente dauern
MAX_STDIN = 9_500_000  # Claude Code nimmt höchstens 10 MB über stdin
SCHEMA_TURNS = 3  # die Antwort im festen Format braucht manchmal eine zweite Runde (sonst error_max_turns)
EXPIRED_FILE = core.APP_DIR / "KI" / "claude-anmeldung-abgelaufen"
PROBE_MODEL = "claude-haiku-5-5"  # günstigster Probeaufruf nach abgelaufener Anmeldung
STATUS_TTL = 60  # Sekunden, so lange gilt ein geprüfter Anmeldestatus
# Aus dem Finder gestartet kennt die App nur einen kurzen PATH: übliche Installationsorte selbst prüfen
CANDIDATES = (Path.home() / ".local/bin/claude", Path.home() / ".claude/local/claude",
              Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude"))

_status: dict = {"checked": 0.0, "value": None}


class CLIError(Exception):
    pass


def binary() -> str | None:
    if found := shutil.which("claude"):
        return found
    return next((str(p) for p in CANDIDATES if p.is_file() and os.access(p, os.X_OK)), None)


def _env() -> dict[str, str]:
    """Umgebung für `claude`, ohne Einstellungen einer umgebenden Claude-Code-Sitzung."""
    return {k: v for k, v in os.environ.items()
            if not (k == "CLAUDECODE" or k.startswith("CLAUDE_CODE_") or k.startswith("ANTHROPIC_"))}


def _mark_expired(expired: bool) -> None:
    if expired:
        EXPIRED_FILE.parent.mkdir(parents=True, exist_ok=True)
        EXPIRED_FILE.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    else:
        EXPIRED_FILE.unlink(missing_ok=True)
    _status["checked"] = 0.0


def _probe() -> bool:
    """Kleinster echter Aufruf: gilt die Anmeldung wieder?"""
    try:
        run("Antworte nur mit: ok", "Antworte knapp.", PROBE_MODEL)
        return True
    except CLIError:
        return False


def status(refresh: bool = False) -> dict:
    """{installed, logged_in, expired, method, email}. Wird kurz zwischengespeichert, der Aufruf dauert etwas.
    refresh=True prüft frisch; nach abgelaufener Anmeldung mit einem kleinen Probeaufruf."""
    if not refresh and _status["value"] and time.time() - _status["checked"] < STATUS_TTL:
        return _status["value"]
    claude = binary()
    value = {"installed": bool(claude), "logged_in": False, "expired": False, "method": "none", "email": ""}
    if claude:
        try:
            done = subprocess.run([claude, "auth", "status"], capture_output=True, text=True, timeout=20,
                                  env=_env())
            data = json.loads(done.stdout or "{}")
            value.update(logged_in=done.returncode == 0 and bool(data.get("loggedIn")),
                         method=str(data.get("authMethod") or "none"), email=str(data.get("email") or ""))
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            core.log(f"Claude: Anmeldestatus nicht lesbar ({error})")
        if value["logged_in"] and EXPIRED_FILE.exists() and not (refresh and _probe()):
            value.update(logged_in=False, expired=True)
    _status.update(checked=time.time(), value=value)
    return value


def open_login() -> None:
    """Öffnet das Terminal mit `claude auth login`; die Anmeldung selbst passiert im Browser."""
    claude = binary()
    if not claude:
        raise CLIError("Claude Code ist nicht installiert (StudyHub-Installer erneut ausführen)")
    app_platform.run_in_terminal(f"'{claude}' auth login")
    _status["checked"] = 0.0  # beim nächsten Blick neu prüfen


def run(prompt: str, system: str, model: str, schema: dict | None = None, read_dirs: list[Path] | None = None,
        max_turns: int = 1) -> dict:
    """Eine Anfrage an Claude. read_dirs: Ordner, aus denen Claude Dateien lesen darf (Werkzeug Read).
    Liefert {output, model, tokens_in, tokens_out, cache_read, cache_write, cost_usd_estimate}."""
    if schema:
        max_turns = max(max_turns, SCHEMA_TURNS)
    claude = binary()
    if not claude:
        raise CLIError("Claude Code ist nicht installiert (StudyHub-Installer erneut ausführen)")
    if len(prompt.encode("utf-8")) > MAX_STDIN:
        raise CLIError("Dokument zu groß für eine Anfrage, bitte aufteilen")
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    command = [claude, "-p", "--output-format", "json", "--model", model, "--system-prompt", system,
               "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands",
               "--permission-mode", "dontAsk", "--max-turns", str(max_turns)]
    if read_dirs:
        command += ["--tools", "Read", "--allowedTools", "Read"]
        for folder in read_dirs:
            command += ["--add-dir", str(folder)]
    else:
        command += ["--tools", ""]
    if schema:
        command += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    try:
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=TIMEOUT,
                              cwd=WORK_DIR, encoding="utf-8", env=_env())
    except subprocess.TimeoutExpired:
        raise CLIError("Claude hat zu lange gebraucht, bitte noch einmal versuchen") from None
    except OSError as error:
        raise CLIError(f"Claude Code lässt sich nicht starten ({error.strerror})") from None
    try:
        data = json.loads(done.stdout)
    except ValueError:
        detail = (done.stderr or done.stdout or "").strip().splitlines()[-1:] or ["keine Ausgabe"]
        raise CLIError(f"Claude Code: {detail[0][:200]}") from None
    if data.get("is_error") or done.returncode != 0:
        message = str(data.get("result") or data.get("subtype") or "unbekannter Fehler")
        if "login" in message.lower() or "auth" in message.lower():
            _mark_expired(True)
            core.log(f"Claude: Anmeldung ungültig ({message[:120]})")
            raise CLIError("Claude ist nicht angemeldet (Einstellungen › KI › Bei Claude anmelden)")
        raise CLIError(f"Claude: {message[:300]}")
    if schema:
        if "structured_output" not in data:
            raise CLIError("Claude hat kein Ergebnis im verlangten Format geliefert")
        output = data["structured_output"]
    else:
        output = str(data.get("result") or "")
    if EXPIRED_FILE.exists():
        _mark_expired(False)
    usage = data.get("usage") or {}
    return {"output": output, "model": model,
            "tokens_in": usage.get("input_tokens", 0), "tokens_out": usage.get("output_tokens", 0),
            "cache_read": usage.get("cache_read_input_tokens", 0),
            "cache_write": usage.get("cache_creation_input_tokens", 0),
            "cost_usd_estimate": data.get("total_cost_usd")}
