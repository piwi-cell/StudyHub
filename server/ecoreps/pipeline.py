"""Abgleich eines ecoreps-Kurses: Struktur, Kapitel und Bilder holen, Kapitel-PDFs setzen und ablegen.

Neu abgerufen wird ein Kapitel nur, wenn sich sein Änderungsstand in der Kursstruktur geändert hat;
neu gesetzt nur, wenn sich Kapitelinhalt, Vorlage oder Einstellung geändert haben. Der Abruf geht über
ein Objekt mit den Methoden course(), chapter(id), image(url) und pdf(html_datei, fußzeile) (siehe
fetch.Client); Tests ersetzen es durch eine Attrappe.
"""

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path

import segno

import ai
import core
import markdown_docs
from ecoreps import links, parse, render, site, store, transcribe, videos
from ecoreps.fetch import CourseLocked, Forbidden, LoginRequired, RateLimited
from ecoreps.store import image_suffix

MAX_FORBIDDEN_IN_ROW = 15  # so viele gesperrte Kapitel hintereinander: Kurs abgelaufen (nur Vorschau frei)


def qr_svg(url: str) -> str:
    """QR-Code als SVG zum Einbetten in die Videokarte."""
    return segno.make(url, error="m").svg_inline(scale=1, border=0, dark="#1d1f23", omitsize=True)


def _render_key(raw: dict, solutions: str, texts: dict[str, str], links: dict[str, str]) -> str:
    payload = (json.dumps([raw, texts, links], sort_keys=True, ensure_ascii=False)
               + f"|{render.TEMPLATE_VERSION}|{solutions}")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _folder_name(chapter) -> str:
    return " ".join(x for x in (chapter.nr, chapter.title) if x)


def sync_course(slug: str, client, stop: Callable[[], bool] = lambda: False,
                progress: Callable[[int, int, str], None] | None = None,
                transcriber: Callable[[list[Path], str], dict[Path, str]] | None = None,
                downloader: Callable | None = None, *, pdf_only: bool = False) -> dict:
    """Gleicht einen Kurs ab. Liefert Zähler und die Liste neuer bzw. geänderter PDFs (relativ zum Spiegel).

    Mit der Einstellung „abschrift“ schreibt Claude dabei jedes noch nicht abgeschriebene Bild ab
    (transcriber, Standard transcribe.transcribe; Tests ersetzen ihn). Mit der Einstellung „videos“ lädt er
    danach die Videos der nicht ausgelassenen Bereiche (downloader, Standard videos.download_with_ytdlp)."""
    folder = store.course_folders().get(slug)
    if not folder:
        raise store.StoreError("Kurs ist noch keinem Kursordner zugeordnet")
    settings = store.load_settings()
    if pdf_only:
        settings = {**settings, "videos": False, "abschrift": False}
        transcriber = None
    solutions = settings["loesungen"]
    model = core.load_config().get("claude_model") or ai.DEFAULT_CLAUDE_MODEL
    if settings["abschrift"] and transcriber is None:
        if not transcribe.ready():
            raise transcribe.TranscribeError("Für die Abschrift bei Claude anmelden (Einstellungen › KI › Claude Abo)")
        transcriber = transcribe.transcribe
    skeleton = parse.course_skeleton(client.course())
    store.save_raw(store.course_file(slug), skeleton)
    course = parse.parse_course(skeleton)
    index = store.load_index(slug)
    entries = [(col, ch, parents) for col, ch, parents in course.walk_paths() if ch.has_content]
    result = {"kapitel": len(entries), "neu": [], "unveraendert": 0, "fehler": [], "abgeschrieben": 0,
              "videos": [], "videos_vorhanden": 0}
    video_state = {"an": bool(settings["videos"]), "aus": set(settings["videos_aus"].get(slug, [])),
                   "downloader": downloader, "gesehen": set()}
    base = store.tech_dir() / slug
    forbidden_in_row = 0
    for number, (column, chapter, parents) in enumerate(entries, 1):
        if number > 1 and (number - 1) % 10 == 0:
            store.save_index(slug, index)
        if stop():
            break
        if progress:
            progress(number, len(entries), _folder_name(chapter))
            client.notice = (lambda text, n=number: progress(n, len(entries), text))
        client.stop = stop
        known = index.get(chapter.id, {})
        listed = chapter.changed_at  # Änderungsstand laut Kursstruktur (parse_chapter überschreibt ihn)
        try:
            raw_file = store.chapter_file(slug, chapter.id)
            raw = store.load_raw(raw_file)
            if raw is None or not listed or known.get("stand") != listed:
                raw = client.chapter(chapter.id)
                store.save_raw(raw_file, raw)
            parse.parse_chapter(raw, chapter)
            forbidden_in_row = 0
            if video_state["an"] and not stop():  # Videos vor dem Satz: die Karte verlinkt dann gleich lokal
                name = _folder_name(chapter)
                shown = (lambda done, total, _title, n=number, name=name:
                         progress(n, len(entries), f"{name} · Video {done} von {total}")) if progress else None
                _chapter_videos(slug, folder, course, (column, chapter, parents), video_state, stop, result, shown)
            if not any(p.image_url for p in chapter.parts):
                index[chapter.id] = {"stand": listed}
                continue
            relative = store.pdf_relative(column.folder, chapter.nr, chapter.title,
                                          tuple(_folder_name(p) for p in parents))
            images = _download_images(slug, chapter, client)
            texts, note = _texts(images, transcriber, model, result)
            video_links = _video_links(slug, chapter)
            # Die Einstellung „Lösungen“ ändert nur Kapitel mit Lösungen; andere nicht neu setzen
            has_solutions = any(p.kind == render.SOLUTION for p in chapter.parts)
            key = _render_key(raw, solutions if has_solutions else render.SOLUTIONS_INLINE, texts, video_links)
            pdf_file = core.MIRROR_DIR / folder / relative
            if known.get("satz") == key and known.get("pdf") == relative and pdf_file.is_file():
                result["unveraendert"] += 1
                index[chapter.id] = {**known, "stand": listed}
                _save_markdown(course, column, chapter, texts, pdf_file, f"{folder}/{relative}")
                _note(result, chapter, note)
                continue
            sources = {pid: path.relative_to(base).as_posix() for pid, path in images.items()}
            html = render.chapter_html(course.title, column.title, chapter, qr=qr_svg, solutions=solutions,
                                       image_src=lambda p, sources=sources: sources.get(p.id, ""), texts=texts,
                                       video_link=lambda v, found=video_links, url=chapter.url:
                                       found.get(v.vimeo_id, url))
            html_file = base / f".satz-{chapter.id}.html"  # neben images/, damit relative Bildpfade passen
            html_file.write_text(html, encoding="utf-8")
            try:
                pdf = client.pdf(html_file, f"{course.title} · {_folder_name(chapter)}")
            finally:
                html_file.unlink(missing_ok=True)
            written = store.write_library_file(folder, relative, pdf)
            if written:
                result["neu"].append(written)
            else:
                result["unveraendert"] += 1
            index[chapter.id] = {"stand": listed, "satz": key, "pdf": relative}
            _save_markdown(course, column, chapter, texts, pdf_file, f"{folder}/{relative}")
            _note(result, chapter, note)
        except (LoginRequired, RateLimited, CourseLocked, transcribe.AbortError):
            store.save_index(slug, index)
            raise
        except Forbidden as error:  # einzelnes Kapitel gesperrt (z. B. Altklausuren, Lernpläne): überspringen
            forbidden_in_row += 1
            result["fehler"].append(f"{_folder_name(chapter)}: {error}")
            if forbidden_in_row >= MAX_FORBIDDEN_IN_ROW:
                store.save_index(slug, index)
                raise CourseLocked(f"Zugang zum Kurs bei ecoreps abgelaufen ({forbidden_in_row} Kapitel hintereinander "
                                   "gesperrt, nur Vorschau-Kapitel frei): auf ecoreps.de „Kurs reaktivieren“, "
                                   "dann erneut abgleichen") from None
        except Exception as error:  # ein kaputtes Kapitel hält den Kurs nicht auf
            message = re.sub(r"\s+", " ", str(error))[:200]
            core.log(f"ecoreps: {_folder_name(chapter)}: {message}")
            result["fehler"].append(f"{_folder_name(chapter)}: {message}")
    store.save_index(slug, index)
    _write_site(slug, folder, result)
    if video_state["an"] or result["videos"]:
        core.log(f"ecoreps: {len(result['videos'])} Videos geladen, {result['videos_vorhanden']} schon vorhanden")
    core.log(f"ecoreps: {course.title}: {len(result['neu'])} PDF neu oder geändert, {result['abgeschrieben']} Bilder "
             f"abgeschrieben, "
             f"{result['unveraendert']} unverändert, {len(result['fehler'])} Fehler")
    return result


def _write_site(slug: str, folder: str, result: dict) -> None:
    """Kursseite (HTML mit aufklappbaren Videos) neben die Videos legen; ohne Zielordner entfällt die Datei,
    der Tab „ecoreps“ in StudyHub zeigt die Seite trotzdem."""
    try:
        result["kursseite"] = site.write_site(slug, folder)
    except store.StoreError:
        result["kursseite"] = None
    except Exception as error:  # die PDFs sind fertig; eine kaputte Seite hält den Lauf nicht auf
        message = re.sub(r"\s+", " ", str(error))[:200]
        core.log(f"ecoreps: Kursseite: {message}")
        result["fehler"].append(f"Kursseite: {message}")


def _chapter_videos(slug, folder, course, entry, state, stop, result, progress=None) -> None:
    """Videos eines Kapitels laden. Fehlt der Zielordner oder wird der Platz knapp, bleiben die Videos für den
    Rest des Laufs aus; die PDFs laufen weiter."""
    jobs = [job for job in videos.plan(course, [entry], state["aus"]) if job["vimeo_id"] not in state["gesehen"]]
    state["gesehen"].update(job["vimeo_id"] for job in jobs)  # Altklausuren nach Thema verweisen auf nach Termin
    if not jobs:
        return
    try:
        loaded = videos.sync_videos(slug, folder, jobs, stop, progress, state["downloader"])
    except store.StoreError as error:
        result["fehler"].append(f"Videos: {error}")
        state["an"] = False
        return
    result["videos"].extend(loaded["geladen"])
    result["videos_vorhanden"] += loaded["vorhanden"]
    result["fehler"].extend(loaded["fehler"])
    if loaded.get("voll"):
        state["an"] = False


def _video_links(slug: str, chapter) -> dict[str, str]:
    """Vimeo-ID -> Link auf den Linkdienst (links.py) für die geladenen Videos dieses Kapitels."""
    ids = {v.vimeo_id for part in chapter.parts for v in part.videos}
    return {vimeo_id: links.video_link(slug, vimeo_id) for vimeo_id in sorted(ids) if site.local_video(slug, vimeo_id)}


def _note(result: dict, chapter, note: str) -> None:
    if note:
        core.log(f"ecoreps: {_folder_name(chapter)}: {note}")
        result["fehler"].append(f"{_folder_name(chapter)}: {note}")


def _download_images(slug: str, chapter, client) -> dict[str, Path]:
    """Abschnittsbilder holen, die noch nicht lokal liegen. Liefert Abschnitts-ID -> Bilddatei."""
    images = {}
    for part in chapter.parts:
        if not part.image_url:
            continue
        path = store.image_file(slug, part.image_url, image_suffix(part.image_url))
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(client.image(part.image_url))
        images[part.id] = path
    return images


def _texts(images: dict[str, Path], transcriber, model: str, result: dict) -> tuple[dict[str, str], str]:
    """Abschriften je Abschnitt: vorhandene aus dem Zwischenspeicher, fehlende über den transcriber (falls an).
    Liefert (Abschriften, Fehlermeldung oder "")."""
    files = list(dict.fromkeys(images.values()))
    known = {path: text for path in files if (text := transcribe.cached(path)) is not None}
    error = ""
    if transcriber and len(known) < len(files):
        try:
            done = transcriber(files, model)
            result["abgeschrieben"] += sum(1 for path in files if path not in known and path in done)
            known.update(done)
        except transcribe.TranscribeError as failure:
            if transcribe.needs_login(failure):
                raise transcribe.AbortError(str(failure)) from None
            error = f"Abschrift: {failure}"
    return {pid: known[path] for pid, path in images.items() if path in known}, error


def _save_markdown(course, column, chapter, texts: dict[str, str], pdf_file: Path, relative: str) -> None:
    """Markdown-Fassung aus den Abschriften, sobald alle Abschnitte abgeschrieben sind."""
    parts = [p for p in chapter.parts if p.image_url]
    if not parts or any(p.id not in texts for p in parts) or not pdf_file.is_file():
        return
    head = markdown_docs.read_header(markdown_docs.md_path(relative))
    if head and head["art"] == "claude" and head["hash"] == ai.file_hash(pdf_file):
        return
    markdown_docs.save(pdf_file, relative, transcribe.chapter_markdown(course.title, column.title, chapter, texts))
