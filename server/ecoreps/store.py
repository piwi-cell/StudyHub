"""Ablage der ecoreps-Quelle.

Technik (nie im sichtbaren Ordner): <Datenordner>/ecoreps/
    kurse.json                      ecoreps-Kurs -> Kursordner in StudyHub
    <slug>/course.json              Kursstruktur, nur die von StudyHub gelesenen Felder
    <slug>/chapters/<id>.json       Rohantwort je Kapitel (neu setzen ohne erneuten Abruf)
    <slug>/images/<sha256>.<endung> Abschnittsbilder
Sichtbar: im Spiegel unter <Kurs>/ecoreps/<NN Bereich>/<Nr Titel>.pdf. Von dort kopiert der Abgleich
sie in den Zielordner, wie eigene Uploads (PFERD läuft mit on_conflict = no-delete).
Videos (videos.py) liegen dagegen direkt im Zielordner unter <Kurs>/ecoreps/Videos/…: nicht doppelt auf der
Platte und nie in der Weitergabe an Tablets, die nur aus dem Spiegel kopiert.

Alle Schreibvorgänge in den Spiegel laufen über write_library_file(), damit sie später an einer Stelle
um Metadaten (Quelle, Herkunft, Hash) und das Ereignis „datei.neu“ ergänzt werden können.
"""

import hashlib
import json
import re
import shutil
import threading
import time
from pathlib import Path

import core
import courses
import library

FOLDER = "ecoreps"
MAX_NAME = 120


class StoreError(Exception):
    pass


def tech_dir() -> Path:
    return core.APP_DIR / FOLDER  # erst beim Aufruf auflösen: Tests und --demo setzen den Datenordner


def _slug(slug: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}", slug or ""):
        raise StoreError(f"Ungültiger Kurs-Kürzel: {slug!r}")
    return slug


def _id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9]{1,64}", value or ""):
        raise StoreError(f"Ungültige Kapitel-ID: {value!r}")
    return value


def slug_from_input(text: str) -> str:
    """Kurskürzel aus einer Eingabe: das Kürzel selbst oder die Kursadresse
    https://ecoreps.de/courses/course/<kürzel>[/…]."""
    text = (text or "").strip()
    match = re.search(r"ecoreps\.de/courses/course/([^/?#]+)", text)
    return _slug(match.group(1) if match else text)


def remove_course(slug: str) -> None:
    """Zuordnung lösen. Abgelegte PDFs bleiben im Kursordner, die Technik-Daten des Kurses werden gelöscht."""
    mapping = course_folders()
    mapping.pop(_slug(slug), None)
    save_raw(tech_dir() / "kurse.json", mapping)
    shutil.rmtree(tech_dir() / slug, ignore_errors=True)


def course_file(slug: str) -> Path:
    return tech_dir() / _slug(slug) / "course.json"


def chapter_file(slug: str, chapter_id: str) -> Path:
    return tech_dir() / _slug(slug) / "chapters" / f"{_id(chapter_id)}.json"


def image_file(slug: str, url: str, suffix: str = ".png") -> Path:
    """Bild nach Hash seiner Adresse; ecoreps vergibt je Inhalt eine eigene Adresse."""
    if not re.fullmatch(r"\.[a-z0-9]{2,5}", suffix):
        raise StoreError(f"Ungültige Dateiendung: {suffix!r}")
    return tech_dir() / _slug(slug) / "images" / f"{hashlib.sha256(url.encode('utf-8')).hexdigest()}{suffix}"


IMAGE_SUFFIXES = {".png", ".webp", ".jpg", ".jpeg", ".gif", ".svg"}


def image_suffix(url: str) -> str:
    """Dateiendung eines Abschnittsbilds nach seiner Adresse (ohne erkennbare Endung: .png)."""
    suffix = Path(url.split("?")[0]).suffix.lower()
    return suffix if suffix in IMAGE_SUFFIXES else ".png"


def save_raw(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def load_raw(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def course_folders() -> dict[str, str]:
    """Zuordnung ecoreps-Kurs (slug) -> Kursordner im Spiegel."""
    return load_raw(tech_dir() / "kurse.json") or {}


def set_course_folder(slug: str, folder: str) -> str:
    """Ordnet einen ecoreps-Kurs einem Kursordner zu. Der Ordner darf ein ILIAS-Kurs sein oder ein
    eigener, nur für ecoreps (z. B. ein Kurs ohne ILIAS-Gegenstück)."""
    name = core.nfc(courses.safe_folder_name(folder))
    if name.startswith("."):
        raise StoreError("Ungültiger Kursordner")
    mapping = course_folders()
    mapping[_slug(slug)] = name
    save_raw(tech_dir() / "kurse.json", mapping)
    return name


def rename_folder(old: str, new: str) -> None:
    """Kursordner umbenannt: Zuordnung mitziehen, sonst verschwindet ecoreps aus dem Fach."""
    mapping = course_folders()
    if old in mapping.values():
        mapping = {slug: new if folder == old else folder for slug, folder in mapping.items()}
        save_raw(tech_dir() / "kurse.json", mapping)


def login_file() -> Path:
    return tech_dir() / "anmeldung.json"


def set_logged_in(on: bool) -> None:
    """Merkt sich, ob die letzte Anmeldung bei ecoreps erkannt bzw. vom Server abgelehnt wurde (keine Zugangsdaten)."""
    save_raw(login_file(), {"angemeldet": on})


def save_my_courses(courses: list[dict]) -> None:
    """Kursliste des ecoreps-Kontos merken (nur Kürzel, Titel, freigeschaltet); ein Schreiber (Hintergrund-Aufgabe)."""
    save_raw(tech_dir() / "meine-kurse.json", {"zeit": time.time(), "kurse": courses})


def my_courses() -> dict | None:
    return load_raw(tech_dir() / "meine-kurse.json")


def logged_in() -> bool | None:
    """None: unbekannt (Profil aus einer älteren Fassung)."""
    return (load_raw(login_file()) or {}).get("angemeldet")


_progress_lock = threading.Lock()


def progress(slug: str) -> dict[str, list[str]]:
    """Lernstand der Kursseite: „erledigt“ (Kapitel-IDs) und „zu“ (eingeklappte Themen und Bereiche)."""
    data = load_raw(tech_dir() / _slug(slug) / "fortschritt.json") or {}
    return {kind: list(data.get(kind) or []) for kind in ("erledigt", "zu")}


def set_progress(slug: str, kind: str, item: str, on: bool) -> dict[str, list[str]]:
    """Kapitel abhaken („erledigt“) oder Thema einklappen („zu“) bzw. beides zurücknehmen."""
    if kind not in ("erledigt", "zu"):
        raise StoreError(f"Unbekannter Lernstand: {kind!r}")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", item):
        raise StoreError("Ungültige Kennung")
    with _progress_lock:
        data = progress(slug)
        items = set(data[kind])
        items.add(item) if on else items.discard(item)
        data[kind] = sorted(items)
        save_raw(tech_dir() / _slug(slug) / "fortschritt.json", data)
    return data


def safe_file_name(name: str) -> str:
    name = re.sub(r"[\x00-\x1f/:\\]", "-", core.nfc(name))
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:MAX_NAME].rstrip(" .") or "Kapitel"


def pdf_relative(column_folder: str, nr: str, title: str, parents: tuple[str, ...] = ()) -> str:
    """Pfad eines Kapitel-PDFs innerhalb des Kursordners: ecoreps/<NN Bereich>/[<Oberkapitel>/…]<Nr Titel>.pdf.
    parents: Namen der übergeordneten Kapitel (z. B. „01 Klausur HWS 2024“), damit gleichnamige Kapitel wie
    „Aufgabe 1“ verschiedener Klausuren getrennt bleiben."""
    stem = safe_file_name(" ".join(x for x in (nr, title) if x))
    folders = "/".join(safe_file_name(p) for p in (column_folder, *parents))
    return f"{FOLDER}/{folders}/{stem}.pdf"


def load_index(slug: str) -> dict:
    """Abrufstand je Kapitel: {kapitel_id: {"stand": …, "satz": …, "pdf": …}}."""
    return load_raw(tech_dir() / _slug(slug) / "index.json") or {}


def save_index(slug: str, index: dict) -> None:
    save_raw(tech_dir() / _slug(slug) / "index.json", index)


SETTINGS = {"loesungen": "inline", "abschrift": False, "videos": False, "videos_aus": {}, "videolink": "kursseite",
            "videoqualitaet": "540"}
# videoqualitaet: höchste Bildhöhe der geladenen Videos ("360", "540", "720", "beste"); 540p spart Platz, Folien
# bleiben lesbar
# videos_aus: {kurs: [Bereichstitel]} – Bereiche, deren Videos nicht geladen werden (Speicher begrenzen)


def load_settings() -> dict:
    return {**SETTINGS, **(load_raw(tech_dir() / "einstellungen.json") or {})}


def save_settings(settings: dict) -> dict:
    merged = {**load_settings(), **{k: v for k, v in settings.items() if k in SETTINGS}}
    save_raw(tech_dir() / "einstellungen.json", merged)
    return merged


def set_video_column(slug: str, column: str, enabled: bool) -> dict:
    """Videos eines Bereichs (z. B. „Altklausuren nach Thema“) laden oder auslassen."""
    off = dict(load_settings()["videos_aus"])
    columns = set(off.get(_slug(slug), []))
    columns.discard(column) if enabled else columns.add(column)
    if columns:
        off[slug] = sorted(columns)
    else:
        off.pop(slug, None)
    return save_settings({"videos_aus": off})


def load_video_index(slug: str) -> dict:
    """Geladene Videos: {vimeo_id: {"datei": relativer Pfad im Kursordner, "bytes": Größe}}."""
    return load_raw(tech_dir() / _slug(slug) / "videos.json") or {}


def save_video_index(slug: str, index: dict) -> None:
    save_raw(tech_dir() / _slug(slug) / "videos.json", index)


def video_root(course_folder: str) -> Path:
    """<Zielordner>/<Kurs>/ecoreps – Wurzel der Videos; ohne Zielordner gibt es keinen sichtbaren Ort."""
    target = library.library_dir()
    if target is None:
        raise StoreError("Für Videos zuerst einen Zielordner wählen (Einstellungen › Abgleich)")
    course_folder = core.nfc(course_folder)
    if not course_folder or course_folder.startswith(".") or "/" in course_folder:
        raise StoreError("Ungültiger Kursordner")
    return target / course_folder / FOLDER


def place_video(course_folder: str, relative: str, source: Path) -> str:
    """Verschiebt ein fertig geladenes Video nach <Zielordner>/<Kurs>/ecoreps/<relative>; einziger Schreibweg
    für Videos. Eine vorhandene Datei bleibt stehen (dann bekommt das neue Video eine Nummer). Liefert den
    tatsächlich genutzten Pfad relativ zu video_root()."""
    root = video_root(course_folder)
    relative = core.nfc(relative)
    if not relative.startswith("Videos/") or any(p.startswith(".") or p == ".." for p in Path(relative).parts):
        raise StoreError("Ziel liegt nicht im Videoordner")
    path = root / relative
    number = 2
    while path.exists():
        path = path.with_name(f"{Path(relative).stem} ({number}){path.suffix}")
        number += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), path)
    result = path.relative_to(root).as_posix()
    core.log(f"ecoreps: Video {course_folder}/ecoreps/{result} gespeichert ({path.stat().st_size // 1_000_000} MB)")
    return result


def write_library_file(course_folder: str, relative: str, data: bytes) -> str | None:
    """Schreibt eine Datei in den Spiegel unter <Kurs>/ecoreps/…; einziger Schreibweg in die Bibliothek.

    Unveränderte Inhalte werden nicht neu geschrieben (sonst entstünde im Zielordner bei jedem Lauf eine
    „aktualisiert“-Kopie). Liefert den relativen Pfad im Spiegel oder None, wenn nichts zu tun war.
    """
    course_folder = core.nfc(course_folder)
    if not course_folder or course_folder.startswith(".") or "/" in course_folder:
        raise StoreError("Ungültiger Kursordner")
    if not core.nfc(relative).startswith(f"{FOLDER}/"):
        raise StoreError("Ziel liegt nicht im ecoreps-Ordner")
    base = (core.MIRROR_DIR / course_folder / FOLDER).resolve()
    path = (core.MIRROR_DIR / course_folder / relative).resolve()
    if base not in path.parents or any(part.startswith(".") for part in Path(relative).parts):
        raise StoreError("Ziel liegt außerhalb des Kursordners")
    if path.is_file() and hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(data).digest():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")  # versteckt: der Abgleich überspringt Punktdateien
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    result = core.nfc(path.relative_to(core.MIRROR_DIR.resolve()).as_posix())
    core.log(f"ecoreps: {result} gespeichert ({len(data) // 1000} KB)")
    return result
