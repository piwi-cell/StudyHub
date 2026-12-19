"""Eigene Dateien in einen Kurs hochladen (zusätzlich zu dem, was von ILIAS kommt).

Hochgeladene Dateien landen im Spiegel unter <Kurs>/Eigene Dateien/.
Ein ganzer Ordner oder eine ZIP („Takeout“, z. B. selbst geladene ecoreps-Kapitel und -Videos) landet mit
seiner Gliederung unter <Kurs>/Eigene Dateien/<Name>/ (import_tree). Videos gehen dabei nicht in den Spiegel,
sondern direkt in den Zielordner unter <Kurs>/Videos/<Name>/: Sie sind groß, und alles im Spiegel kann an
GoodNotes oder in den KI-Index gehen. Dort behandelt die App sie
wie ILIAS-Dateien: StudyHub zeigt sie, die KI arbeitet damit, und der nächste Abgleich
kopiert sie in den Zielordner. PFERD läuft mit on_conflict = no-delete und löscht sie nicht.
"""

import contextlib
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

import core

FOLDER = "Eigene Dateien"
GENERAL = "Allgemein"  # kursübergreifender Bereich (Lernstrategien, Uni-Material); im Spiegel wie ein Kursordner
# Kategorien unter <Kurs>/Eigene Dateien/ (Baustein „Eingang“ sortiert dorthin, im Tab „Dokumente“ per Klick änderbar);
# „Organisatorisches“: Verwaltungsunterlagen wie erlaubte Taschenrechner, Anmeldung, Prüfungsordnung
CATEGORIES = ("Skript", "Übung", "Altklausur", "Lösung", "Lernstrategie", "Organisatorisches", "Formelsammlung",
              "Sonstiges")
SUMMARY_FOLDER = "Eigene Zusammenfassungen"  # StudyHub zeigt sie im Tab „Zusammenfassung“
MAX_TEXT = 200_000  # Zeichen für eine in StudyHub geschriebene Zusammenfassung
MAX_BYTES = 100_000_000
# Nur Unterlagen: „Öffnen“ startet Dateien mit der Standard-App, ausführbare Typen sind daher tabu
ALLOWED = {
    ".pdf", ".txt", ".md", ".csv", ".tex", ".rtf",
    ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".odp", ".ods",
    ".pages", ".key", ".numbers", ".png", ".jpg", ".jpeg", ".gif", ".heic", ".zip",
}


VIDEOS = {".mp4", ".m4v", ".mov", ".mkv", ".webm"}
VIDEO_FOLDER = "Videos"
SKIP = {"__MACOSX", ".DS_Store", "Thumbs.db"}


class UploadError(Exception):
    pass


def course_folders(config: dict) -> set[str]:
    """Kursordner, in die hochgeladen werden darf: konfigurierte Kurse und vorhandene Ordner im Spiegel."""
    names = {s["name"].split("/")[0] for s in config.get("courses", {}).values()}
    if core.MIRROR_DIR.exists():
        names |= {p.name for p in core.MIRROR_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")}
    return {core.nfc(n) for n in names}


def clean_name(filename: str) -> str:
    name = core.nfc(Path(filename.replace("\\", "/")).name).strip()
    name = re.sub(r"[\x00-\x1f:/]", "-", name)
    if not name or name.startswith("."):
        raise UploadError("Ungültiger Dateiname")
    if Path(name).suffix.lower() not in ALLOWED:
        raise UploadError(f"{name}: Dateityp wird nicht unterstützt (erlaubt: PDF, Office, Text, Bilder, ZIP)")
    stem, suffix = Path(name).stem[:150], Path(name).suffix.lower()
    return f"{stem}{suffix}"


def target_path(config: dict, course: str, filename: str, folder_name: str = FOLDER) -> Path:
    """Freier Zielpfad im Spiegel; vorhandene Dateien werden nie überschrieben („Name (2).pdf“)."""
    course = core.nfc(course)
    if course not in course_folders(config):
        raise UploadError(f"Unbekannter Kurs: {course}")
    if folder_name not in (FOLDER, SUMMARY_FOLDER):
        raise UploadError("Ungültiger Ordner")
    name = clean_name(filename)
    folder = (core.MIRROR_DIR / course / folder_name).resolve()
    if core.MIRROR_DIR.resolve() not in folder.parents:
        raise UploadError("Ungültiger Kurs")
    path, n = folder / name, 2
    while path.exists():
        path, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
    return path


def save(config: dict, course: str, filename: str, chunks, folder_name: str = FOLDER) -> str:
    """Speichert die Datei (chunks: iterierbare Bytes-Blöcke). Liefert den relativen Pfad im Spiegel."""
    path = target_path(config, course, filename, folder_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp, size = path.with_name(f".{path.name}.upload"), 0
    try:
        with open(tmp, "wb") as out:
            for chunk in chunks:
                size += len(chunk)
                if size > MAX_BYTES:
                    raise UploadError(f"{path.name}: größer als 100 MB")
                out.write(chunk)
        if size == 0:
            raise UploadError(f"{path.name}: Datei ist leer")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    relative = core.nfc(path.relative_to(core.MIRROR_DIR.resolve()).as_posix())
    core.log(f"Upload: {relative} ({size // 1000} KB)")
    return relative


def save_summary_text(config: dict, course: str, title: str, text: str) -> str:
    """In StudyHub geschriebene Zusammenfassung als Markdown-Datei unter „Eigene Zusammenfassungen“."""
    title = re.sub(r"\s+", " ", title).strip()[:120]
    if not title:
        raise UploadError("Bitte einen Titel angeben")
    if not text.strip():
        raise UploadError("Die Zusammenfassung ist leer")
    if len(text) > MAX_TEXT:
        raise UploadError("Die Zusammenfassung ist zu lang (höchstens 200.000 Zeichen)")
    return save(config, course, f"{title}.md", [text.encode("utf-8")], SUMMARY_FOLDER)


def place(config: dict, course: str, category: str, source: Path) -> str:
    """Datei aus dem Eingang nach <Kurs>/Eigene Dateien/<Kategorie>/ verschieben (Baustein „Eingang“). „Allgemein“
    ist immer erlaubt und entsteht beim ersten Ablegen. Nie überschreiben; liefert den relativen Pfad im Spiegel."""
    course, category = core.nfc(course), _clean_part(category)
    if course != GENERAL and course not in course_folders(config):
        raise UploadError(f"Unbekannter Kurs: {course}")
    if not category:
        raise UploadError("Ungültige Kategorie")
    name = clean_name(source.name)
    folder = (core.MIRROR_DIR / course / FOLDER / category).resolve()
    if core.MIRROR_DIR.resolve() not in folder.parents:
        raise UploadError("Ungültiger Kurs")
    path, n = folder / name, 2
    while path.exists():
        path, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
    folder.mkdir(parents=True, exist_ok=True)
    shutil.move(source, path)
    relative = core.nfc(path.relative_to(core.MIRROR_DIR.resolve()).as_posix())
    core.log(f"Eingang: {relative}")
    return relative


def recategorize(config: dict, relative: str, category: str) -> str:
    """Eigene Datei <Kurs>/Eigene Dateien[/<alt>]/<Name> in eine andere Kategorie verschieben (Korrektur im Tab
    „Dokumente“). Bleibt im selben Kurs, überschreibt nie; liefert den neuen relativen Pfad."""
    if category not in CATEGORIES:
        raise UploadError(f"Unbekannte Kategorie: {category}")
    parts = PurePosixPath(core.nfc(relative)).parts
    if len(parts) not in (3, 4) or parts[1] != FOLDER:
        raise UploadError("Nur eigene Dateien lassen sich neu einsortieren")
    source = (core.MIRROR_DIR / relative).resolve()
    if core.MIRROR_DIR.resolve() not in source.parents or not source.is_file():
        raise UploadError("Datei nicht gefunden")
    if len(parts) == 4 and parts[2] == category:
        return core.nfc(relative)
    folder = (core.MIRROR_DIR / parts[0] / FOLDER / category).resolve()
    name = source.name
    path, n = folder / name, 2
    while path.exists():
        path, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
    folder.mkdir(parents=True, exist_ok=True)
    shutil.move(source, path)
    old = source.parent
    while old.name != FOLDER and old != core.MIRROR_DIR.resolve() and not any(old.iterdir()):
        old.rmdir()  # leer gewordene Kategorie aufräumen
        old = old.parent
    new = core.nfc(path.relative_to(core.MIRROR_DIR.resolve()).as_posix())
    core.log(f"Neu einsortiert: {relative} → {new}")
    return new


def _clean_part(part: str) -> str:
    part = re.sub(r"[\x00-\x1f:/\\]", "-", core.nfc(part)).strip()
    return "" if part in ("", ".", "..") else part[:150]


def _tree_items(source: Path, archive: zipfile.ZipFile | None):
    """(relativer Pfad als Teile, Größe, Öffner) für jede Datei eines Ordners oder einer ZIP; versteckte
    Dateien und macOS-Reste übersprungen. Pfade aus der ZIP werden bereinigt (kein ../, keine absoluten Pfade)."""
    if source.is_dir():
        for path in sorted(source.rglob("*")):
            parts = path.relative_to(source).parts
            if path.is_file() and not any(p.startswith(".") or p in SKIP for p in parts):
                yield parts, path.stat().st_size, lambda path=path: open(path, "rb")
        return
    for info in archive.infolist():
        parts = tuple(_clean_part(p) for p in PurePosixPath(info.filename.replace("\\", "/")).parts)
        if info.is_dir() or not all(parts) or any(p.startswith(".") or p in SKIP for p in parts):
            continue
        yield parts, info.file_size, lambda info=info: archive.open(info)


def _copy_items(items: list, docs_root: Path, video_root: Path | None, result: dict) -> None:
    for parts, size, opener in items:
        relative = "/".join(parts)
        suffix = Path(parts[-1]).suffix.lower()
        if suffix in VIDEOS:
            if video_root is None:
                result["fehler"].append(f"{relative}: Videos brauchen einen Zielordner (Einstellungen › Abgleich)")
                continue
            target, kind = video_root.joinpath(*[_clean_part(p) for p in parts]), "videos"
        elif suffix in ALLOWED - {".zip"}:
            if size > MAX_BYTES:
                result["fehler"].append(f"{relative}: größer als 100 MB")
                continue
            target, kind = docs_root.joinpath(*[_clean_part(p) for p in parts]), "dokumente"
        else:
            result["fehler"].append(f"{relative}: Dateityp wird nicht übernommen")
            continue
        if target.exists():
            if target.stat().st_size == size:
                result["vorhanden"] += 1
                continue
            n = 2
            while target.exists():
                target, n = target.with_name(f"{Path(parts[-1]).stem} ({n}){suffix}"), n + 1
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.import")
        try:
            with opener() as src, open(tmp, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
            tmp.replace(target)
            result[kind] += 1
        except OSError as error:
            result["fehler"].append(f"{relative}: {error.strerror or error}")
        finally:
            tmp.unlink(missing_ok=True)


def import_tree(config: dict, course: str, source: Path) -> dict:
    """Ordner oder ZIP in einen Kurs übernehmen, Gliederung bleibt. Unterlagen → Spiegel
    <Kurs>/Eigene Dateien/<Name>/…, Videos → <Zielordner>/<Kurs>/Videos/<Name>/…. Schon vorhandene Dateien
    gleicher Größe werden übersprungen (erneuter Import nach einem Nachladen ist harmlos), nie überschrieben."""
    course = core.nfc(course)
    if course not in course_folders(config):
        raise UploadError(f"Unbekannter Kurs: {course}")
    source = source.expanduser()
    if not (source.is_dir() or (source.is_file() and zipfile.is_zipfile(source))):
        raise UploadError("Bitte einen Ordner oder eine ZIP-Datei wählen")
    name = _clean_part(source.stem if source.is_file() else source.name) or "Import"
    docs_root = (core.MIRROR_DIR / course / FOLDER / name).resolve()
    target_dir = config.get("target_dir")
    video_root = Path(target_dir).expanduser() / course / VIDEO_FOLDER / name if target_dir else None
    result = {"ordner": f"{course}/{FOLDER}/{name}", "dokumente": 0, "videos": 0, "vorhanden": 0, "fehler": []}
    with contextlib.ExitStack() as stack:
        try:
            archive = stack.enter_context(zipfile.ZipFile(source)) if source.is_file() else None
            items = list(_tree_items(source, archive))
        except (zipfile.BadZipFile, OSError) as error:
            raise UploadError(f"Lässt sich nicht lesen: {error}") from None
        _copy_items(items, docs_root, video_root, result)
    if not (result["dokumente"] or result["videos"] or result["vorhanden"]):
        raise UploadError("; ".join(result["fehler"][:5]) or "Keine Dateien gefunden")
    core.log(f"Import: {source.name} → {course} ({result['dokumente']} Unterlagen, {result['videos']} Videos, "
             f"{result['vorhanden']} schon vorhanden, {len(result['fehler'])} übersprungen)")
    return result
