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

import core
from ecoreps import parse, render, store
from ecoreps.fetch import LoginRequired

IMAGE_SUFFIXES = {".png", ".webp", ".jpg", ".jpeg", ".gif", ".svg"}


def qr_svg(url: str) -> str:
    """QR-Code als SVG zum Einbetten in die Videokarte."""
    return segno.make(url, error="m").svg_inline(scale=1, border=0, dark="#1d1f23", omitsize=True)


def image_suffix(url: str) -> str:
    suffix = Path(url.split("?")[0]).suffix.lower()
    return suffix if suffix in IMAGE_SUFFIXES else ".png"


def _render_key(raw: dict, solutions: str) -> str:
    payload = json.dumps(raw, sort_keys=True, ensure_ascii=False) + f"|{render.TEMPLATE_VERSION}|{solutions}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _folder_name(chapter) -> str:
    return " ".join(x for x in (chapter.nr, chapter.title) if x)


def sync_course(slug: str, client, stop: Callable[[], bool] = lambda: False,
                progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Gleicht einen Kurs ab. Liefert Zähler und die Liste neuer bzw. geänderter PDFs (relativ zum Spiegel)."""
    folder = store.course_folders().get(slug)
    if not folder:
        raise store.StoreError("Kurs ist noch keinem Kursordner zugeordnet")
    solutions = store.load_settings()["loesungen"]
    skeleton = parse.course_skeleton(client.course())
    store.save_raw(store.course_file(slug), skeleton)
    course = parse.parse_course(skeleton)
    index = store.load_index(slug)
    entries = [(col, ch, parents) for col, ch, parents in course.walk_paths() if ch.has_content]
    result = {"kapitel": len(entries), "neu": [], "unveraendert": 0, "fehler": []}
    base = store.tech_dir() / slug
    for number, (column, chapter, parents) in enumerate(entries, 1):
        if stop():
            break
        if progress:
            progress(number, len(entries), _folder_name(chapter))
        known = index.get(chapter.id, {})
        listed = chapter.changed_at  # Änderungsstand laut Kursstruktur (parse_chapter überschreibt ihn)
        try:
            raw_file = store.chapter_file(slug, chapter.id)
            raw = store.load_raw(raw_file)
            if raw is None or not listed or known.get("stand") != listed:
                raw = client.chapter(chapter.id)
                store.save_raw(raw_file, raw)
            parse.parse_chapter(raw, chapter)
            if not any(p.image_url for p in chapter.parts):
                index[chapter.id] = {"stand": listed}
                continue
            relative = store.pdf_relative(column.folder, chapter.nr, chapter.title,
                                          tuple(_folder_name(p) for p in parents))
            key = _render_key(raw, solutions)
            if known.get("satz") == key and known.get("pdf") == relative \
                    and (core.MIRROR_DIR / folder / relative).is_file():
                result["unveraendert"] += 1
                index[chapter.id] = {**known, "stand": listed}
                continue
            images = {}
            for part in chapter.parts:
                if not part.image_url:
                    continue
                path = store.image_file(slug, part.image_url, image_suffix(part.image_url))
                if not path.is_file():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(client.image(part.image_url))
                images[part.id] = path.relative_to(base).as_posix()
            html = render.chapter_html(course.title, column.title, chapter, qr=qr_svg, solutions=solutions,
                                       image_src=lambda p, images=images: images.get(p.id, ""))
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
        except LoginRequired:
            store.save_index(slug, index)
            raise
        except Exception as error:  # ein kaputtes Kapitel hält den Kurs nicht auf
            message = re.sub(r"\s+", " ", str(error))[:200]
            core.log(f"ecoreps: {_folder_name(chapter)}: {message}")
            result["fehler"].append(f"{_folder_name(chapter)}: {message}")
    store.save_index(slug, index)
    core.log(f"ecoreps: {course.title}: {len(result['neu'])} PDF neu oder geändert, "
             f"{result['unveraendert']} unverändert, {len(result['fehler'])} Fehler")
    return result
