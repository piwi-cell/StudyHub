"""Artefakte & Links je Kurs (Fachlogik des Bausteins „Artefakte“).

StudyHub bündelt hier, was außerhalb liegt: vor allem eigene Claude-Artefakte (claude.ai), aber auch andere
Lernseiten im Netz. Gespeichert wird nur der Verweis (Titel, Adresse, Notiz), geöffnet wird im Standardbrowser.
Lernstand und KI-Funktionen eines Artefakts bleiben so in claude.ai, wo sie hingehören.

Daten: <data_dir>/links.json = {Kursordner: [Eintrag, …]} mit Eintrag = {id, titel, url, notiz, art, quelle,
erstellt}. id = Hash der Adresse (dieselbe Adresse ist je Kurs nur einmal da).
"""

import hashlib
import html
import time
from pathlib import Path
from urllib.parse import urlsplit

import core

STORE_NAME = "links.json"
MAX_LINKS = 100  # je Kurs
MAX_TITLE = 120
MAX_NOTE = 300
MAX_URL = 2000


class LinkError(Exception):
    """Ungültiger Eintrag oder unbekannter Eintrag."""


def _store(data_dir: Path) -> Path:
    return data_dir / STORE_NAME


def _locked(data_dir: Path):
    """Sperre für Lesen-Ändern-Schreiben (Server und MCP-Prozess schreiben dieselbe Datei)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    return core.locked(_store(data_dir))


def _load(data_dir: Path) -> dict[str, list[dict]]:
    return core.load_json(_store(data_dir), {})


def _save(data_dir: Path, data: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    core.save_json(_store(data_dir), {k: v for k, v in data.items() if v})


def link_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]


def kind(url: str) -> str:
    """„artefakt“ für Claude-Artefakte (claude.ai/…/artifact…, *.claude.site), sonst „link“."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host == "claude.site" or host.endswith(".claude.site"):
        return "artefakt"
    if host in ("claude.ai", "www.claude.ai") and "/artifact" in parts.path:
        return "artefakt"
    return "link"


def clean_url(url: str) -> str:
    """Nur https-Adressen ohne Zugangsdaten; Leerraum weg. Wirft LinkError."""
    url = (url or "").strip()
    if len(url) > MAX_URL:
        raise LinkError("Adresse zu lang")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise LinkError("Bitte eine vollständige https-Adresse angeben (z. B. https://claude.ai/artifact/…)")
    if parts.username or parts.password:
        raise LinkError("Adresse mit Zugangsdaten ist nicht erlaubt")
    if any(c.isspace() for c in url):
        raise LinkError("Adresse enthält Leerzeichen")
    return url


def _clean_text(value: str, limit: int, field: str, required: bool = False) -> str:
    value = " ".join((value or "").split())
    if required and not value:
        raise LinkError(f"{field} fehlt")
    if len(value) > limit:
        raise LinkError(f"{field} zu lang (höchstens {limit} Zeichen)")
    return value


def links(data_dir: Path, course: str) -> list[dict]:
    return list(_load(data_dir).get(course, []))


def all_links(data_dir: Path) -> dict[str, list[dict]]:
    return _load(data_dir)


def add_link(data_dir: Path, course: str, titel: str, url: str, notiz: str = "", quelle: str = "studyhub") -> dict:
    """Eintrag anlegen. Gibt es die Adresse im Kurs schon, werden Titel und Notiz aktualisiert (nichts doppelt)."""
    url = clean_url(url)
    titel = _clean_text(titel, MAX_TITLE, "Titel", required=True)
    notiz = _clean_text(notiz, MAX_NOTE, "Notiz")
    with _locked(data_dir):
        data = _load(data_dir)
        entries = data.setdefault(course, [])
        lid = link_id(url)
        entry = next((e for e in entries if e["id"] == lid), None)
        if entry:
            entry.update(titel=titel, notiz=notiz or entry.get("notiz", ""))
        else:
            if len(entries) >= MAX_LINKS:
                raise LinkError(f"Höchstens {MAX_LINKS} Einträge je Kurs")
            entry = {"id": lid, "titel": titel, "url": url, "notiz": notiz, "art": kind(url), "quelle": quelle,
                     "erstellt": int(time.time())}
            entries.append(entry)
        _save(data_dir, data)
        return dict(entry)


def update_link(data_dir: Path, course: str, lid: str, titel: str | None = None, notiz: str | None = None) -> dict:
    with _locked(data_dir):
        data = _load(data_dir)
        entry = next((e for e in data.get(course, []) if e["id"] == lid), None)
        if not entry:
            raise LinkError("Eintrag nicht gefunden")
        if titel is not None:
            entry["titel"] = _clean_text(titel, MAX_TITLE, "Titel", required=True)
        if notiz is not None:
            entry["notiz"] = _clean_text(notiz, MAX_NOTE, "Notiz")
        _save(data_dir, data)
        return dict(entry)


def delete_link(data_dir: Path, course: str, lid: str) -> dict:
    with _locked(data_dir):
        data = _load(data_dir)
        entries = data.get(course, [])
        entry = next((e for e in entries if e["id"] == lid), None)
        if not entry:
            raise LinkError("Eintrag nicht gefunden")
        data[course] = [e for e in entries if e["id"] != lid]
        _save(data_dir, data)
        return entry


def get_link(data_dir: Path, course: str, lid: str) -> dict:
    entry = next((e for e in links(data_dir, course) if e["id"] == lid), None)
    if not entry:
        raise LinkError("Eintrag nicht gefunden")
    return entry


def rename_course(data_dir: Path, old: str, new: str) -> None:
    with _locked(data_dir):
        data = _load(data_dir)
        if old not in data:
            return
        moved = data.pop(old)
        known = {e["id"] for e in data.get(new, [])}
        data[new] = data.get(new, []) + [e for e in moved if e["id"] not in known]
        _save(data_dir, data)


def escaped(entries: list[dict]) -> list[dict]:
    """Für die Oberfläche: Texte HTML-maskiert (die Oberfläche setzt sie direkt ein)."""
    return [{**e, "titel": html.escape(e["titel"]), "notiz": html.escape(e.get("notiz", "")),
             "url": html.escape(e["url"]), "host": html.escape(urlsplit(e["url"]).hostname or "")} for e in entries]
