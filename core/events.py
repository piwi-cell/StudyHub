"""Ereignisse: dauerhafte Warteschlange in SQLite, damit auch der Hintergrund-Abgleich (launchd, ohne laufende
App) melden kann, was passiert ist. Die App stellt die Ereignisse beim nächsten Lauf zu.

Tabellen in APP_DIR/kursbibliothek.sqlite3 (dieselbe Datei wie das Verzeichnis der Kursbibliothek, damit eine
neue Datei und ihr Ereignis in einer Transaktion stehen):
  events   id (fortlaufend), kind, payload (JSON), created (Unix-Zeit)
  cursors  consumer, last_id: bis wohin ein Abnehmer (Baustein oder Kerndienst) gelesen hat

Ein neuer Abnehmer beginnt beim aktuellen Stand (keine alten Ereignisse). Wer zugestellt bekommt, bestätigt
mit ack(); bis dahin bleibt das Ereignis für ihn offen. Ereignisse älter als KEEP_DAYS fallen weg.
"""

import json
import sqlite3
import time
from contextlib import closing

import core

# Arten und ihr Inhalt
KINDS = {
    "datei.neu": "path, course, source",  # neu im Spiegel (ILIAS, Upload, ecoreps)
    "datei.geaendert": "path, course, source",  # Inhalt geändert
    "datei.entfernt": "path, course",  # fehlt im Spiegel
    "abgleich.fertig": "neu, kopiert",  # ILIAS-Abgleich beendet (Zahlen dieses Laufs)
}
KEEP_DAYS = 30
DB_FILE = core.APP_DIR / "kursbibliothek.sqlite3"  # = library.DB_FILE

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, payload TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cursors (consumer TEXT PRIMARY KEY, last_id INTEGER NOT NULL);
"""


def connect() -> sqlite3.Connection:
    """Verbindung zur gemeinsamen Datei (WAL, Wartezeit bei paralleler Schreibung)."""
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_FILE, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def emit(kind: str, payload: dict, db: sqlite3.Connection | None = None) -> None:
    """Ereignis einreihen. Mit db läuft es in der Transaktion des Aufrufers."""
    if kind not in KINDS:
        raise ValueError(f"Unbekannte Ereignisart: {kind}")
    row = (kind, json.dumps(payload, ensure_ascii=False), time.time())
    if db is not None:
        db.execute("INSERT INTO events (kind, payload, created) VALUES (?, ?, ?)", row)
        return
    with closing(connect()) as own, own:
        own.execute("INSERT INTO events (kind, payload, created) VALUES (?, ?, ?)", row)


def _latest(db: sqlite3.Connection) -> int:
    return db.execute("SELECT COALESCE(MAX(id), 0) FROM events").fetchone()[0]


def reset(consumer: str) -> None:
    """Abnehmer auf den aktuellen Stand setzen (z. B. beim Einschalten eines Bausteins)."""
    with closing(connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO cursors VALUES (?, ?)", (consumer, _latest(db)))


def fetch(consumer: str, kinds: set[str] | None = None, limit: int = 500) -> tuple[list[dict], int]:
    """Offene Ereignisse eines Abnehmers, älteste zuerst ({id, kind, created, **payload}), nur der gewünschten
    Arten, und die höchste gelesene id (zum Bestätigen, auch wenn nichts Passendes dabei war). Ein unbekannter
    Abnehmer wird beim aktuellen Stand angelegt und bekommt nichts."""
    with closing(connect()) as db:
        row = db.execute("SELECT last_id FROM cursors WHERE consumer = ?", (consumer,)).fetchone()
        if row is None:
            latest = _latest(db)
            with db:
                db.execute("INSERT OR IGNORE INTO cursors VALUES (?, ?)", (consumer, latest))
            return [], latest
        rows = db.execute("SELECT * FROM events WHERE id > ? ORDER BY id LIMIT ?", (row["last_id"], limit)).fetchall()
    found = [{**json.loads(e["payload"]), "id": e["id"], "kind": e["kind"], "created": e["created"]}
             for e in rows if kinds is None or e["kind"] in kinds]
    return found, rows[-1]["id"] if rows else row["last_id"]


def ack(consumer: str, event_id: int) -> None:
    """Bis einschließlich event_id gelesen."""
    with closing(connect()) as db, db:
        db.execute("INSERT INTO cursors VALUES (?, ?) ON CONFLICT(consumer) DO UPDATE SET "
                   "last_id = MAX(last_id, excluded.last_id)", (consumer, event_id))


def prune(days: int = KEEP_DAYS) -> int:
    """Alte Ereignisse löschen; liefert die Anzahl."""
    with closing(connect()) as db, db:
        return db.execute("DELETE FROM events WHERE created < ?", (time.time() - days * 86400,)).rowcount
