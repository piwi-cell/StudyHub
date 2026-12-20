"""Kursvideos von ecoreps herunterladen (Schritt D).

ecoreps bettet Vimeo-Videos ein, die Vimeo nur mit der ecoreps-Seite als Referer ausliefert. Geladen wird
wie im bisherigen Downloader: yt-dlp mit Referer, Bild- und Tonspur mit dem ffmpeg aus imageio-ffmpeg
zusammengeführt.

Videos gehen nie an Tablets: Sie liegen nicht im Spiegel (von dort kopiert der Abgleich in den Zielordner
und GoodNotes), sondern direkt im Zielordner unter <Kurs>/ecoreps/Videos/<Bereich>/…/<Nr Titel>[ · Video n].mp4,
gegliedert wie die PDFs; „Video n“ ist dieselbe Nummer wie auf der Videokarte im PDF. Jedes Video wird
einmal geladen (Index je Kurs nach Vimeo-ID); was du dort löschst, wird nicht erneut geladen.

Die Videokarte im PDF verlinkt auf studyhub://video/<kurs>/<vimeo-id>. Vorschau öffnet weder file:-Links
noch Launch-Aktionen oder relative Links (Mac-Test 16.12.2026), wohl aber Links eines eigenen Schemas nach
einer Rückfrage. macOS gibt den Klick an StudyHub (Info.plist: CFBundleURLTypes, main.py), open_video_url()
sucht das Video im Index und öffnet es. Der Link nennt nur Kurs und Video, nicht den Pfad: verschobene
Ordner brechen keine PDFs.
"""

import re
import shutil
from collections.abc import Callable
from pathlib import Path

import app_platform
import core
from ecoreps import store

MIN_FREE = 5 * 1024**3  # nicht laden, wenn danach weniger als 5 GB frei wären
PLAYER = "https://player.vimeo.com/video/{}"
# Warnungen von yt-dlp, die beim Laden der ecoreps-Videos immer kommen und folgenlos sind (Mac-Test 16.12.2026:
# alle Videos vollständig mit Bild und Ton): fehlendes curl_cffi für „impersonation“ und eine nicht lesbare
# XML-Antwort von Vimeo, auf die yt-dlp verzichtet.
HARMLESS = ("no impersonate target is available", "Failed to parse XML")


class VideoError(Exception):
    pass


def _folder_name(chapter) -> str:
    return " ".join(x for x in (chapter.nr, chapter.title) if x)


SCHEME = "studyhub"


def video_url(slug: str, vimeo_id: str) -> str:
    return f"{SCHEME}://video/{store._slug(slug)}/{vimeo_id}"


def video_path(url: str) -> Path:
    """Datei zu einem Link studyhub://video/<kurs>/<vimeo-id>; StoreError, wenn es sie nicht gibt."""
    match = re.fullmatch(rf"{SCHEME}://video/([A-Za-z0-9][A-Za-z0-9_-]{{0,80}})/(\d{{1,20}})/?", url.strip())
    if not match:
        raise store.StoreError("Unbekannter StudyHub-Link")
    slug, vimeo_id = match.groups()
    folder = store.course_folders().get(slug)
    entry = store.load_video_index(slug).get(vimeo_id)
    if not folder or not entry:
        raise store.StoreError("Dieses Video ist (noch) nicht geladen")
    root = store.video_root(folder)
    path = (root / entry["datei"]).resolve()
    if root.resolve() not in path.parents:
        raise store.StoreError("Ungültiger Videopfad")
    if not path.is_file():
        raise store.StoreError(f"Video nicht gefunden, wohl gelöscht oder verschoben: {entry['datei']}")
    return path


def open_video_url(url: str) -> None:
    """Klick auf eine Videokarte: Video in QuickTime öffnen, sonst Hinweis zeigen."""
    try:
        path = video_path(url)
    except store.StoreError as error:
        core.log(f"ecoreps: Videolink {url}: {error}")
        app_platform.alert("StudyHub", str(error))
        return
    app_platform.play_video(path)


def _existing(path: Path) -> Path:
    """Nächster vorhandener Ordner (der Videoordner entsteht erst beim ersten Video)."""
    while not path.exists() and path.parent != path:
        path = path.parent
    return path


def plan(course, chapters: list, skipped_columns: set[str] = frozenset()) -> list[dict]:
    """Ladeliste in Lesereihenfolge: je Video ein Eintrag {vimeo_id, referer, relative, title}.

    chapters: (Bereich, Kapitel mit Abschnitten, übergeordnete Kapitel). Dasselbe Video (Altklausuren
    nach Thema verweisen auf Abschnitte nach Termin) wird nur beim ersten Vorkommen eingeplant."""
    jobs, seen = [], set()
    for column, chapter, parents in chapters:
        if column.title in skipped_columns:
            continue
        videos = [v for part in chapter.parts for v in part.videos]
        for number, video in enumerate(videos, 1):
            if video.vimeo_id in seen:
                continue
            seen.add(video.vimeo_id)
            stem = _folder_name(chapter) + (f" · Video {number}" if len(videos) > 1 else "")
            folders = [store.safe_file_name(x) for x in (column.folder, *(_folder_name(p) for p in parents))]
            jobs.append({"vimeo_id": video.vimeo_id, "referer": chapter.url, "title": stem,
                         "relative": "/".join(["Videos", *folders, f"{store.safe_file_name(stem)}.mp4"])})
    return jobs


QUALITIES = ("360", "540", "720", "beste")
_NEXT_UP = {"360": "540", "540": "720", "720": "1080"}


def video_format(quality: str) -> str:
    """yt-dlp-Formatauswahl: genau <quality> Pixel Bildhöhe, sonst die beste bis zur nächsten Stufe (manche
    ecoreps-Videos haben 360/720/1080, aber kein 540; Mac-Befund 20.12.), sonst das kleinste Format."""
    if quality not in _NEXT_UP:
        return "bv*+ba/b"
    up = _NEXT_UP[quality]
    return f"bv*[height={quality}]+ba/bv*[height<={up}]+ba/b[height<={up}]/wv*+ba/w"


def download_with_ytdlp(vimeo_id: str, referer: str, target_stem: Path, stop: Callable[[], bool]) -> Path:
    """Lädt ein Video nach <target_stem>.mp4 und liefert den Pfad (Qualität laut Einstellung „videoqualitaet“)."""
    import imageio_ffmpeg
    import yt_dlp

    def hook(_status):
        if stop():
            raise yt_dlp.utils.DownloadCancelled("angehalten")

    class Log:  # Meldungen von yt-dlp ins StudyHub-Protokoll, nicht auf die Konsole
        def debug(self, _msg):
            pass

        def info(self, _msg):
            pass

        def warning(self, msg):
            if not any(known in msg for known in HARMLESS):
                core.log(f"ecoreps-Video {vimeo_id}: {msg}")

        def error(self, msg):
            core.log(f"ecoreps-Video {vimeo_id}: {msg}")

    options = {
        "outtmpl": f"{target_stem}.%(ext)s",
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "http_headers": {"Referer": referer},  # Vimeo spielt die Videos nur eingebettet auf ecoreps ab
        "merge_output_format": "mp4",
        "format": video_format(store.load_settings().get("videoqualitaet", "540")),
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "logger": Log(),
        "progress_hooks": [hook],
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(PLAYER.format(vimeo_id), download=True)
    done = [Path(d["filepath"]) for d in (info or {}).get("requested_downloads", []) if d.get("filepath")]
    path = next((p for p in done if p.is_file()), None) or next(iter(sorted(target_stem.parent.glob(
        f"{target_stem.name}.*"))), None)
    if not path or not path.is_file():
        raise VideoError("yt-dlp hat keine Datei geliefert")
    return path


def sync_videos(slug: str, course_folder: str, jobs: list[dict], stop: Callable[[], bool] = lambda: False,
                progress: Callable[[int, int, str], None] | None = None,
                downloader: Callable[[str, str, Path, Callable[[], bool]], Path] | None = None) -> dict:
    """Lädt alle noch nicht geladenen Videos der Ladeliste in den Zielordner.

    Liefert {"geladen": [relative Pfade], "vorhanden": n, "fehler": [Meldungen]}. Bricht ab, wenn der
    Zielordner fehlt oder der Platz knapp wird; einzelne Fehler halten die übrigen Videos nicht auf."""
    downloader = downloader or download_with_ytdlp
    root = store.video_root(course_folder)
    index = store.load_video_index(slug)
    todo = [job for job in jobs if job["vimeo_id"] not in index]
    result = {"geladen": [], "vorhanden": len(jobs) - len(todo), "fehler": []}
    temp = store.tech_dir() / slug / "video-tmp"
    try:
        for number, job in enumerate(todo, 1):
            if stop():
                break
            if shutil.disk_usage(_existing(root)).free < MIN_FREE:
                result["fehler"].append("Videos: weniger als 5 GB frei, Laden angehalten")
                result["voll"] = True
                break
            if progress:
                progress(number, len(todo), job["title"])
            temp.mkdir(parents=True, exist_ok=True)
            try:
                file = downloader(job["vimeo_id"], job["referer"], temp / job["vimeo_id"], stop)
                written = store.place_video(course_folder, job["relative"], file)
            except Exception as error:  # ein Video hält die übrigen nicht auf
                if stop():
                    break
                message = " ".join(str(error).split())[:200]
                core.log(f"ecoreps-Video {job['title']}: {message}")
                result["fehler"].append(f"Video {job['title']}: {message}")
                continue
            index[job["vimeo_id"]] = {"datei": written, "bytes": (root / written).stat().st_size}
            store.save_video_index(slug, index)
            result["geladen"].append(written)
    finally:
        shutil.rmtree(temp, ignore_errors=True)  # halbe Downloads nie liegen lassen
    return result
