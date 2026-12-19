"""ecoreps-Paket: den ganzen ecoreps-Bestand sichern (Takeout) und auf einem zweiten Rechner einlesen (Import).

Nur zur eigenen Sicherung. Die Inhalte gehören ecoreps bzw. den Dozenten; ich vermute (nicht geprüft), dass
die Nutzungsbedingungen eine Weitergabe ausschließen. Das Paket trägt diesen Hinweis im Manifest.

Format: eine ZIP-Datei ohne Kompression (PDFs, Bilder und mp4 lassen sich nicht weiter packen), Zip64.
    technik/<kürzel>/…   Rohdaten: course.json, index.json, videos.json, fortschritt.json, zuordnung.json,
                         chapters/<id>.json, images/<hash>.<endung>, text/<hash>.md (Abschriften)
    pdf/<kürzel>/…       fertige PDFs, Pfad wie unter <Kurs>/ecoreps/ im Kursordner
    video/<kürzel>/…     Original-mp4 so, wie yt-dlp sie geladen hat (nie umkodiert), Pfad ab Videos/
    manifest.json        zuletzt geschrieben (Hashes entstehen beim Schreiben): Format, Kurse, Dateien mit
                         Größe und SHA-256

Aufgenommen wird nur, was die Positivliste (unten) nennt. Nie im Paket: das Browser-Profil mit den
ecoreps-Cookies (APP_DIR/ecoreps/profile/), anmeldung.json, der Linkschlüssel im Schlüsselbund, Einstellungen,
Zugangsdaten. Die Kursseite und das Abschrift-Markdown entstehen auf dem Zielrechner neu.

Import: Hashes prüfen, vorhandene Dateien nie überschreiben, Index und Lernstand zusammenführen,
erneut importieren erzeugt nichts doppelt.
"""

import hashlib
import json
import re
import shutil
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import app_platform
import core
import courses
import library
from ecoreps import site, store, videos

FORMAT = "studyhub-ecoreps"
VERSION = 1
MANIFEST = "manifest.json"
NOTE = ("Persönliche Sicherung deines eigenen ecoreps-Zugangs. Nicht weitergeben: die Inhalte gehören ecoreps "
        "und den Dozenten.")
CHUNK = 1 << 20

TECH_FILES = ("course.json", "index.json", "videos.json", "fortschritt.json", "zuordnung.json")
_TECH = re.compile(r"(?:course|index|videos|fortschritt|zuordnung)\.json"
                   r"|chapters/[A-Za-z0-9]{1,64}\.json"
                   r"|images/[0-9a-f]{64}\.[a-z0-9]{2,5}"
                   r"|text/[0-9a-f]{64}\.md")
_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}")
_KINDS = ("technik", "pdf", "video")


class TakeoutError(Exception):
    pass


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


# --- Export -----------------------------------------------------------------------------------------------


def _tech_files(slug: str) -> list[tuple[str, Path]]:
    """Positivliste der Technik-Dateien eines Kurses: (Pfad im Paket ohne Präfix, Datei)."""
    base = store.tech_dir() / slug
    found = []
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(base).as_posix()
        if _TECH.fullmatch(relative):
            found.append((relative, path))
    return found


def _plan(include_videos: bool) -> tuple[dict[str, str], list[dict]]:
    """Was ins Paket kommt: ({kürzel: Kursordner}, [{"name", "art", "datei", "kurs"}])."""
    folders = {slug: folder for slug, folder in store.course_folders().items() if store.course_file(slug).is_file()}
    entries: list[dict] = []
    for slug, folder in sorted(folders.items()):
        for relative, path in _tech_files(slug):
            entries.append({"name": f"technik/{slug}/{relative}", "art": "technik", "datei": path, "kurs": slug})
        for chapter in store.load_index(slug).values():
            pdf = chapter.get("pdf") or ""
            path = core.MIRROR_DIR / folder / pdf
            if pdf.startswith(f"{store.FOLDER}/") and path.is_file():
                entries.append({"name": f"pdf/{slug}/{core.nfc(pdf)[len(store.FOLDER) + 1:]}", "art": "pdf",
                                "datei": path, "kurs": slug})
        if include_videos:
            try:
                root = store.video_root(folder)
            except store.StoreError:  # kein Zielordner: es gibt keine Videos
                continue
            for entry in store.load_video_index(slug).values():
                path = (root / entry["datei"]).resolve()
                if root.resolve() in path.parents and path.is_file():
                    entries.append({"name": f"video/{slug}/{core.nfc(entry['datei'])}", "art": "video",
                                    "datei": path, "kurs": slug})
    seen: set[str] = set()
    unique = [e for e in entries if not (e["name"] in seen or seen.add(e["name"]))]
    return folders, unique


def estimate(include_videos: bool = True) -> dict:
    """Größe des Pakets vorab: {"dateien", "bytes", "videos_bytes"}."""
    _, entries = _plan(include_videos)
    total = sum(e["datei"].stat().st_size for e in entries)
    return {"dateien": len(entries), "bytes": total,
            "videos_bytes": sum(e["datei"].stat().st_size for e in entries if e["art"] == "video")}


def default_name() -> str:
    return f"StudyHub-ecoreps-Paket-{time.strftime('%Y-%m-%d')}.zip"


def export_package(target: Path | None = None, include_videos: bool = True,
                   stop: Callable[[], bool] = lambda: False,
                   progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Schreibt das Paket nach `target` (Ordner oder .zip-Datei; Standard: Downloads).

    Liefert {"datei", "dateien", "bytes", "kurse"}. Schreibt erst in eine .part-Datei und benennt am Ende um,
    ein Abbruch hinterlässt nichts."""
    folders, entries = _plan(include_videos)
    if not entries:
        raise TakeoutError("Es gibt noch keinen ecoreps-Bestand zum Sichern (erst einen Kurs abgleichen)")
    target = Path(target) if target else app_platform.downloads_dir()
    if target.suffix.lower() != ".zip":
        target = target / default_name()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise TakeoutError(f"{target.name} gibt es schon in {target.parent}; anderen Ordner wählen")
    total = sum(e["datei"].stat().st_size for e in entries)
    if shutil.disk_usage(target.parent).free < total + videos.MIN_FREE:
        raise TakeoutError(f"Zu wenig Platz in {target.parent}: das Paket braucht {total // 1_000_000} MB "
                           f"plus 5 GB Reserve")
    part = target.with_name(f".{target.name}.part")
    manifest = {"format": FORMAT, "version": VERSION, "erstellt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "hinweis": NOTE, "videos": include_videos, "kurse": folders, "dateien": []}
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, allowZip64=True) as archive:
            for number, entry in enumerate(entries, 1):
                if stop():
                    raise TakeoutError("Abgebrochen")
                if progress:
                    progress(number, len(entries), Path(entry["name"]).name)
                info = zipfile.ZipInfo(entry["name"], time.localtime(entry["datei"].stat().st_mtime)[:6])
                info.compress_type = zipfile.ZIP_STORED
                digest, size = hashlib.sha256(), 0
                with open(entry["datei"], "rb") as source, archive.open(info, "w", force_zip64=True) as out:
                    for block in iter(lambda: source.read(CHUNK), b""):
                        digest.update(block)
                        size += len(block)
                        out.write(block)
                manifest["dateien"].append({"name": entry["name"], "art": entry["art"], "kurs": entry["kurs"],
                                            "bytes": size, "sha256": digest.hexdigest()})
            archive.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    core.log(f"ecoreps: Paket {target} geschrieben ({len(entries)} Dateien, {total // 1_000_000} MB)")
    return {"datei": str(target), "dateien": len(entries), "bytes": total, "kurse": sorted(folders)}


# --- Import -----------------------------------------------------------------------------------------------


def _read_manifest(archive: zipfile.ZipFile) -> dict:
    try:
        manifest = json.loads(archive.read(MANIFEST).decode("utf-8"))
    except (KeyError, ValueError):
        raise TakeoutError("Das ist kein StudyHub-ecoreps-Paket (manifest.json fehlt oder ist unlesbar)") from None
    if manifest.get("format") != FORMAT:
        raise TakeoutError("Das ist kein StudyHub-ecoreps-Paket")
    if not isinstance(manifest.get("version"), int) or manifest["version"] > VERSION:
        raise TakeoutError("Das Paket stammt aus einer neueren StudyHub-Fassung: bitte StudyHub aktualisieren")
    if not isinstance(manifest.get("kurse"), dict) or not isinstance(manifest.get("dateien"), list):
        raise TakeoutError("Das Manifest ist beschädigt")
    return manifest


def _checked(entry: dict, folders: dict[str, str]) -> tuple[str, str]:
    """Prüft einen Manifest-Eintrag und liefert (Kürzel, Pfad im Kurs); ungültige Namen lehnen den Import ab,
    sie sind nie ein Versehen."""
    name = entry.get("name") if isinstance(entry.get("name"), str) else ""
    parts = name.split("/")
    ok = (len(parts) >= 3 and parts[0] == entry.get("art") and parts[0] in _KINDS and _SLUG.fullmatch(parts[1])
          and parts[1] in folders and isinstance(entry.get("sha256"), str)
          and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) and isinstance(entry.get("bytes"), int))
    relative = "/".join(parts[2:])
    if ok:
        ok = not any(p in ("", ".", "..") or p.startswith(".") or "\\" in p or "\x00" in p for p in parts[2:])
    if ok and parts[0] == "technik":
        ok = bool(_TECH.fullmatch(relative))
    if ok and parts[0] == "pdf":
        ok = relative.lower().endswith(".pdf")
    if ok and parts[0] == "video":
        ok = relative.startswith("Videos/")
    if not ok:
        raise TakeoutError(f"Ungültiger Eintrag im Paket: {name[:80]!r}")
    return parts[1], relative


def _extract(archive: zipfile.ZipFile, entry: dict, tmp_dir: Path) -> Path:
    """Entpackt einen Eintrag in eine Zwischendatei und prüft Größe und Hash."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"{entry['sha256'][:16]}.part"
    digest, size = hashlib.sha256(), 0
    try:
        with archive.open(entry["name"]) as source, open(tmp, "wb") as out:
            for block in iter(lambda: source.read(CHUNK), b""):
                digest.update(block)
                size += len(block)
                out.write(block)
    except KeyError:
        raise TakeoutError(f"Im Paket fehlt {entry['name']}") from None
    if size != entry["bytes"] or digest.hexdigest() != entry["sha256"]:
        tmp.unlink(missing_ok=True)
        raise TakeoutError(f"Beschädigt (Hash stimmt nicht): {entry['name']}")
    return tmp


def _merge_json(path: Path, new: dict, kind: str) -> None:
    """Zusammenführen ohne Überschreiben, unter Sperre (Fehlerbild F31)."""
    with core.locked(path):
        old = store.load_raw(path) or {}
        if kind == "fortschritt.json":
            merged = {k: sorted(set(old.get(k) or []) | set(new.get(k) or [])) for k in ("erledigt", "zu")}
        else:  # index.json, videos.json: Eintrag je Schlüssel, Vorhandenes bleibt
            merged = {**new, **old}
        if merged != old:
            core.save_json(path, merged)


def _tech_target(slug: str, relative: str) -> Path:
    base = store.tech_dir() / store._slug(slug)
    path = (base / relative).resolve()
    if base.resolve() not in path.parents:
        raise TakeoutError(f"Ungültiger Pfad: {relative}")
    return path


def import_package(source: Path, stop: Callable[[], bool] = lambda: False,
                   progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Liest ein Paket ein. Liefert {"kurse", "neu", "vorhanden", "fehler": [...], "ohne_videos": bool}.

    Reihenfolge: Technik (Kursstruktur, Bilder), PDFs, Videos, zuletzt die Indizes und die Kursseite. Der Index
    nennt nur, was wirklich vorhanden ist; ein abgebrochener Import lässt sich daher wiederholen."""
    source = Path(source).expanduser()
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise TakeoutError("Bitte die ZIP-Datei des ecoreps-Pakets wählen")
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile:
        raise TakeoutError("Die ZIP-Datei ist beschädigt oder unvollständig (bei Zip64 über 4 GB: "
                           "beim Kopieren abgeschnitten?)") from None
    with archive:
        manifest = _read_manifest(archive)
        folders = {}
        for slug, folder in manifest["kurse"].items():
            store._slug(slug)
            local = store.course_folders().get(slug)
            folders[slug] = local or core.nfc(courses.safe_folder_name(str(folder)))
            if folders[slug].startswith(".") or "/" in folders[slug]:
                raise TakeoutError(f"Ungültiger Kursordner im Paket: {folder!r}")
        entries = [(entry, *_checked(entry, manifest["kurse"])) for entry in manifest["dateien"]]
        total = sum(e["bytes"] for e, _, _ in entries)
        if shutil.disk_usage(core.APP_DIR).free < total + videos.MIN_FREE:
            raise TakeoutError(f"Zu wenig Platz: der Import braucht bis zu {total // 1_000_000} MB plus 5 GB Reserve")
        result = {"kurse": sorted(folders), "neu": 0, "vorhanden": 0, "fehler": [], "ohne_videos": False}
        tmp_dir = store.tech_dir() / "import-tmp"
        order = {art: n for n, art in enumerate(_KINDS)}
        entries.sort(key=lambda item: order[item[0]["art"]])
        loose: dict[str, dict[str, dict]] = {}  # Kürzel -> Dateiname -> geladene Technik-JSON (für die Indizes)
        placed_videos: dict[str, dict] = {}  # Vimeo-ID -> Videoindex-Eintrag mit dem lokalen Pfad
        try:
            for number, (entry, slug, relative) in enumerate(entries, 1):
                if stop():
                    raise TakeoutError("Abgebrochen (bereits Eingelesenes bleibt, erneut importieren setzt fort)")
                if progress:
                    progress(number, len(entries), Path(relative).name)
                try:
                    _import_entry(archive, entry, slug, relative, folders[slug], tmp_dir, result, loose,
                                  placed_videos)
                except (TakeoutError, store.StoreError) as error:  # eine Datei hält die übrigen nicht auf
                    result["fehler"].append(str(error))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        _finish(manifest, folders, loose, placed_videos, result)
    core.log(f"ecoreps: Paket {source.name} eingelesen: {result['neu']} neu, {result['vorhanden']} vorhanden, "
             f"{len(result['fehler'])} Fehler")
    return result


def _import_entry(archive, entry, slug, relative, folder, tmp_dir, result, loose, placed_videos) -> None:
    art = entry["art"]
    if art == "technik":
        target = _tech_target(slug, relative)
        if relative in TECH_FILES:  # JSON, die zusammengeführt wird; course.json bleibt, wenn vorhanden
            tmp = _extract(archive, entry, tmp_dir)
            try:
                data = json.loads(tmp.read_text(encoding="utf-8"))
            except ValueError:
                raise TakeoutError(f"Beschädigt (kein JSON): {entry['name']}") from None
            finally:
                tmp.unlink(missing_ok=True)
            loose.setdefault(slug, {})[relative] = data
            if relative == "course.json":
                if target.is_file():
                    result["vorhanden"] += 1
                else:
                    store.save_raw(target, data)
                    result["neu"] += 1
            return
        if target.is_file() and target.stat().st_size == entry["bytes"]:
            result["vorhanden"] += 1
            return
        tmp = _extract(archive, entry, tmp_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(target)
        result["neu"] += 1
    elif art == "pdf":
        relative_pdf = f"{store.FOLDER}/{relative}"
        if (core.MIRROR_DIR / folder / relative_pdf).is_file():
            result["vorhanden"] += 1
            return
        tmp = _extract(archive, entry, tmp_dir)
        try:
            store.write_library_file(folder, relative_pdf, tmp.read_bytes())
        finally:
            tmp.unlink(missing_ok=True)
        result["neu"] += 1
    else:
        try:
            root = store.video_root(folder)
        except store.StoreError:
            result["ohne_videos"] = True  # kein Zielordner gewählt: PDFs und Rohdaten gehen trotzdem
            return
        target = root / relative
        if target.is_file() and target.stat().st_size == entry["bytes"] and _sha(target) == entry["sha256"]:
            written = relative
            result["vorhanden"] += 1
        else:
            tmp = _extract(archive, entry, tmp_dir)
            try:
                written = store.place_video(folder, relative, tmp)  # nummeriert, falls dort anderes liegt
            finally:
                tmp.unlink(missing_ok=True)
            result["neu"] += 1
        placed_videos[f"{slug}/{relative}"] = {"datei": written, "bytes": entry["bytes"]}


def _finish(manifest, folders, loose, placed_videos, result) -> None:
    """Zuordnung, Indizes und Lernstand zusammenführen, Kursseite neu schreiben."""
    for slug, folder in folders.items():
        if slug not in store.course_folders():
            with core.locked(store.tech_dir() / "kurse.json"):
                store.set_course_folder(slug, folder)
        files = loose.get(slug, {})
        if "index.json" in files:
            _merge_json(store.tech_dir() / slug / "index.json", files["index.json"], "index.json")
        if "zuordnung.json" in files:  # Schlüssel ist der Inhaltshash der Vorlesungsdatei, gilt also auch hier
            _merge_json(store.tech_dir() / slug / "zuordnung.json", files["zuordnung.json"], "zuordnung.json")
        if "fortschritt.json" in files:
            _merge_json(store.tech_dir() / slug / "fortschritt.json", files["fortschritt.json"], "fortschritt.json")
        index = {}
        for vimeo_id, entry in (files.get("videos.json") or {}).items():
            placed = placed_videos.get(f"{slug}/{core.nfc(str(entry.get('datei')))}")
            if placed and re.fullmatch(r"\d{1,20}", str(vimeo_id)):  # nur, was wirklich auf der Platte liegt
                index[vimeo_id] = placed
        if index:
            _merge_json(store.tech_dir() / slug / "videos.json", index, "videos.json")
        if library.library_dir() is not None and store.course_file(slug).is_file():
            try:
                site.write_site(slug, folder)
            except Exception as error:  # die Kursseite ist ersetzbar, der Import nicht gescheitert
                result["fehler"].append(f"Kursseite {slug}: {error}")
