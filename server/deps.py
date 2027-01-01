"""Gemeinsame Hilfen für app.py und die Bausteine (server/features/): Sitzungs-Token, Spiegel, KI-Wahl.

Liegt außerhalb von app.py, damit Bausteine sie ohne Zirkelimport nutzen können.
"""

import os
import secrets
from pathlib import Path

from fastapi import Depends, HTTPException, Query, Request

import ai
import core
import studyhub
from core import MIRROR_DIR

TOKEN = os.environ.get("ILIAS_SYNC_TOKEN") or secrets.token_urlsafe(24)
DEMO = bool(os.environ.get("ILIAS_SYNC_HOME"))


def check_token(request: Request, t: str | None = Query(None)) -> None:
    if not secrets.compare_digest(request.headers.get("x-app-token") or t or "", TOKEN):
        raise HTTPException(403, "Ungültiger Sitzungs-Token")


api = Depends(check_token)


def mirror_path(relative: str) -> Path:
    path = (MIRROR_DIR / relative).resolve()
    if MIRROR_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Datei nicht gefunden")
    return path


def mirror_files(hidden: bool = False) -> list[Path]:
    """Dateien im Spiegel. In StudyHub ausgeblendete Dateien fehlen (überall in der App: Dokumente,
    Lernplan, Suche, MCP); hidden=True liefert nur diese."""
    if not MIRROR_DIR.exists():
        return []
    skip = studyhub.hidden_files()
    return [p for p in MIRROR_DIR.rglob("*")
            if p.is_file() and not p.name.startswith("~$")  # Office-Sperrdateien verschwinden jederzeit
            and not any(part.startswith(".") for part in p.relative_to(MIRROR_DIR).parts)
            and (core.nfc(p.relative_to(MIRROR_DIR).as_posix()) in skip) == hidden]


def require_course(name: str) -> str:
    """Nur Kurse mit Dateien im Spiegel (wie in StudyHub)."""
    if name not in {core.nfc(p.relative_to(MIRROR_DIR).parts[0]) for p in mirror_files()}:
        raise HTTPException(404, "Kurs nicht gefunden")
    return name


def cached_by_path() -> dict[str, dict]:
    return {e["path"]: e for e in ai.all_entries() if "path" in e}


def provider_model(config: dict, provider: str) -> str | None:
    """In den Einstellungen gewähltes Modell eines Anbieters (Gemma wählt sein Modell selbst)."""
    return {ai.CLAUDE_ABO: config.get("claude_model"), "claude": config.get("claude_model"),
            "openai": config.get("openai_model"), "gemini": config.get("gemini_model")}.get(provider)


DEPTHS = ("schnell", "gruendlich")


def chat_depth(choice: str = "") -> str:
    """Modellwahl der Chats („schnell“ oder „gruendlich“), für beide gemeinsam gemerkt. Eine Wahl wird gespeichert."""
    if choice in DEPTHS:
        if core.load_config().get("chat_tiefe") != choice:
            core.update_config(lambda config: config.update(chat_tiefe=choice))
        return choice
    stored = core.load_config().get("chat_tiefe")
    return stored if stored in DEPTHS else DEPTHS[0]


def ai_provider(config: dict) -> str:
    """Gewählter KI-Anbieter. Einmalige Umstellung: das Claude-Abo (headless) wird Standard."""
    if not config.get("abo_standard"):
        config["ai_provider"], config["abo_standard"] = ai.DEFAULT_PROVIDER, True
        core.update_config(lambda fresh: fresh.update(ai_provider=ai.DEFAULT_PROVIDER, abo_standard=True))
    return config.get("ai_provider", ai.DEFAULT_PROVIDER)
