"""Kursbibliothek: der sichtbare Ordner mit allen Kursdateien und ein Verzeichnis darüber (Metadaten).

Die Bibliothek ist der Zielordner aus config.json (target_dir); für Neuinstallationen schlägt StudyHub
~/StudyHub vor. Der Spiegel (APP_DIR/Spiegel) bleibt die Arbeitskopie, aus der der Abgleich kopiert.

Metadaten in APP_DIR/kursbibliothek.sqlite3, Tabelle files, eine Zeile je Datei im Spiegel:
  path      relativ zum Spiegel und zur Bibliothek („<Kurs>/<Ordner>/<Datei>“, NFC), Schlüssel
  course    Kursordner (erster Pfadteil)
  source    Quelle: ilias, upload (Eigene Dateien/Zusammenfassungen) oder ecoreps (<Kurs>/ecoreps/…)
  origin    Herkunft (URL), soweit bekannt; PFERD liefert keine, daher bei ILIAS leer
  kind      Dateiendung ohne Punkt, klein („pdf“)
  size, mtime, hash   Größe, Änderungszeit, Inhalts-Hash wie im KI-Cache (sha256, 24 Zeichen)
  added, updated      erstmals gesehen, zuletzt geändert (Unix-Zeit)
  removed   Zeitpunkt, seit dem die Datei im Spiegel fehlt (sonst NULL); die Zeile bleibt
  sorted_by wer die Datei einsortiert hat (später: KI-Sortierung); NULL = Abgleich bzw. Person

Geschrieben wird aus zwei Prozessen (launchd-Abgleich und App), daher WAL und kurze Transaktionen.
Änderungen gehen zugleich als Ereignisse in die Warteschlange (core/events.py, dieselbe Datei).
"""

import hashlib
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import core
import events

DB_FILE = events.DB_FILE  # Verzeichnis und Ereignisse in einer Datei
DEFAULT_DIR = Path.home() / "StudyHub"  # Vorschlag für Neuinstallationen
UPLOAD_FOLDERS = ("Eigene Dateien", "Eigene Zusammenfassungen")  # wie server/uploads.py
ECOREPS_FOLDER = "ecoreps"  # wie server/ecoreps/store.py

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY, course TEXT NOT NULL, source TEXT NOT NULL, origin TEXT, kind TEXT NOT NULL,
    size INTEGER NOT NULL, mtime REAL NOT NULL, hash TEXT NOT NULL, added REAL NOT NULL, updated REAL NOT NULL,
    removed REAL, sorted_by TEXT);
CREATE INDEX IF NOT EXISTS files_course ON files (course);
"""


def library_dir(config: dict | None = None) -> Path | None:
    """Sichtbarer Bibliotheksordner (heute: Zielordner); None, solange keiner gewählt ist."""
    target = (config or core.load_config()).get("target_dir")
    return Path(target) if target else None


def connect() -> sqlite3.Connection:
    db = events.connect()  # dieselbe Datei, damit Eintrag und Ereignis in einer Transaktion stehen
    db.executescript(SCHEMA)
    return db


def source_of(relative: str) -> str:
    parts = core.nfc(relative).split("/")
    if len(parts) > 2 and parts[1] in UPLOAD_FOLDERS:
        return "upload"
    if len(parts) > 2 and parts[1] == ECOREPS_FOLDER:
        return "ecoreps"
    return "ilias"


def file_hash(path: Path) -> str:
    """Wie ai.file_hash: sha256 des Inhalts, 24 Zeichen."""
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()[:24]


def _mirror_files() -> dict[str, Path]:
    if not core.MIRROR_DIR.exists():
        return {}
    found = {}
    for path in core.MIRROR_DIR.rglob("*"):
        relative = path.relative_to(core.MIRROR_DIR)
        if path.is_file() and not any(part.startswith(".") for part in relative.parts) \
                and not path.name.startswith("~$"):  # Office-Sperrdateien
            found[core.nfc(relative.as_posix())] = path
    return found


def scan(origin: dict[str, str] | None = None, sorted_by: str | None = None) -> list[str]:
    """Gleicht das Verzeichnis mit dem Spiegel ab: neue und geänderte Dateien eintragen (Hash nur bei
    geänderter Größe oder Zeit), fehlende als entfernt markieren, je Änderung ein Ereignis (datei.neu,
    datei.geaendert, datei.entfernt). Der erste Aufruf liest den ganzen Bestand ein, ohne Ereignisse.
    origin: Pfad → URL für neue Einträge. Liefert die neu hinzugekommenen Pfade."""
    now, origin = time.time(), origin or {}
    files = _mirror_files()
    added = []
    with closing(connect()) as db:
        known = {row["path"]: row for row in db.execute("SELECT path, size, mtime, hash, removed FROM files")}
        first_fill = not known

        def emit(kind: str, relative: str, source: str | None = None) -> None:
            if not first_fill:
                payload = {"path": relative, "course": relative.split("/", 1)[0]}
                events.emit(kind, payload | ({"source": source} if source else {}), db)

        for relative, path in sorted(files.items()):
            try:
                stat = path.stat()
                row = known.get(relative)
                if row and row["size"] == stat.st_size and abs(row["mtime"] - stat.st_mtime) < 2 \
                        and row["removed"] is None:
                    continue
                digest = file_hash(path)
            except OSError:  # gerade gelöscht oder nicht lesbar: beim nächsten Mal
                continue
            source = source_of(relative)
            with db:
                if row:
                    db.execute("UPDATE files SET size = ?, mtime = ?, hash = ?, updated = ?, removed = NULL "
                               "WHERE path = ?", (stat.st_size, stat.st_mtime, digest, now, relative))
                    if row["removed"] is not None:  # wieder da
                        emit("datei.neu", relative, source)
                    elif row["hash"] != digest:  # nur Zeit geändert (z. B. kopiert): kein Ereignis
                        emit("datei.geaendert", relative, source)
                else:
                    db.execute("INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
                               (relative, relative.split("/", 1)[0], source, origin.get(relative),
                                path.suffix.lower().lstrip("."), stat.st_size, stat.st_mtime, digest, now, now,
                                sorted_by))
                    emit("datei.neu", relative, source)
                    added.append(relative)
        gone = [p for p, row in known.items() if p not in files and row["removed"] is None]
        with db:
            db.executemany("UPDATE files SET removed = ? WHERE path = ?", [(now, p) for p in gone])
            for relative in gone:
                emit("datei.entfernt", relative)
    if added:
        core.log(f"Kursbibliothek: {len(added)} Dateien neu verzeichnet")
    return added


def entries(course: str | None = None, include_removed: bool = False) -> list[dict]:
    """Einträge des Verzeichnisses, optional nur eines Kurses."""
    query = "SELECT * FROM files WHERE (? IS NULL OR course = ?)" + ("" if include_removed else
                                                                     " AND removed IS NULL")
    with closing(connect()) as db:
        course = core.nfc(course) if course else None
        return [dict(row) for row in db.execute(query + " ORDER BY path", (course, course))]


def rename_folder(old: str, new: str) -> None:
    """Kursordner umbenannt: Pfade und Kurs der Einträge ziehen mit."""
    with closing(connect()) as db, db:
        for (path,) in db.execute("SELECT path FROM files").fetchall():
            if moved := core.moved_path(path, old, new):
                db.execute("DELETE FROM files WHERE path = ?", (moved,))  # Rest eines früheren Namens
                db.execute("UPDATE files SET path = ?, course = ? WHERE path = ?",
                           (moved, moved.split("/", 1)[0], path))
