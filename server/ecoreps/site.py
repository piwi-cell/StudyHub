"""Kursseite: ein ecoreps-Kurs als eine HTML-Seite zum Lernen am Rechner, mit Videos auf der Seite.

Gebaut wird nur aus gespeicherten Daten (Kursstruktur, Kapitel-Rohantworten, Bilder, Abschriften, geladene
Videos), ohne Netz. Dieselbe Seite gibt es zweimal:
- als Datei <Zielordner>/<Kurs>/ecoreps/Kursseite.html mit den Bildern in Kursseite-Bilder/ (Doppelklick,
  jeder Browser, ohne StudyHub; Videos über relative Pfade nach Videos/). Wie die Videos nicht im Spiegel,
  also nie auf dem Tablet.
- im Kurs-Tab „ecoreps“ der App, mit Bildern und Videos über die lokale API (page_html mit anderen Adressen).

Anker: #k-<kapitel-id> für Kapitel, #v-<vimeo-id> für Videos (klappt das Video auf und springt hin).
"""

import re
import shutil
from collections.abc import Callable
from html import escape
from pathlib import Path
from urllib.parse import quote

import core
from ecoreps import parse, render, store, transcribe, videos
from ecoreps.model import SOLUTION, Chapter, Course

FILE_NAME = "Kursseite.html"
IMAGE_DIR = "Kursseite-Bilder"

CSS = """
:root { color-scheme: light dark; --ink:#1d1f23; --sub:#6b7078; --line:#d5d8dd; --bg:#fff; --side:#f5f6f7;
  --accent:#1f9d6b; --sol:#6a5acd; --card:#f6f8f7; }
@media (prefers-color-scheme: dark) { :root { --ink:#e8e9eb; --sub:#9aa0a8; --line:#3a3d42; --bg:#1c1d20;
  --side:#232528; --card:#26292c; } img.bild { background:#fff; border-radius:4px; } }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.5 -apple-system, "Helvetica Neue", Helvetica, Arial, sans-serif; color:var(--ink);
  background:var(--bg); display:flex; }
nav { width:300px; flex:none; height:100vh; position:sticky; top:0; overflow:auto; background:var(--side);
  border-right:1px solid var(--line); padding:14px 10px 40px; font-size:13.5px; }
nav h1 { font-size:16px; margin:0 6px 8px; }
nav input { width:100%; padding:6px 9px; border:1px solid var(--line); border-radius:7px; background:var(--bg);
  color:var(--ink); margin-bottom:10px; font:inherit; }
nav .bereich { font-weight:600; color:var(--sub); text-transform:uppercase; font-size:11px; letter-spacing:.05em;
  margin:14px 6px 4px; }
nav a, nav span.gruppe { display:block; padding:3px 6px; border-radius:6px; color:inherit; text-decoration:none; }
nav a:hover { background:var(--line); }
nav a.leer { color:var(--sub); }
nav .nr { color:var(--accent); font-variant-numeric:tabular-nums; margin-right:5px; }
main { flex:1; min-width:0; max-width:980px; padding:20px 36px 80vh; }
section.kapitel { border-bottom:1px solid var(--line); padding:18px 0 28px; }
section.kapitel .crumb { font-size:12px; color:var(--sub); }
section.kapitel h2 { font-size:21px; margin:2px 0 2px; }
section.kapitel h2 .nr { color:var(--accent); margin-right:8px; }
section.kapitel .meta { font-size:12.5px; color:var(--sub); margin-bottom:10px; }
.teil { margin:14px 0; }
.teil h3 { font-size:15px; margin:0 0 4px; }
.label { display:inline-block; font-size:10.5px; font-weight:600; text-transform:uppercase; letter-spacing:.06em;
  color:var(--accent); border:1px solid var(--accent); border-radius:4px; padding:0 5px; margin-bottom:4px; }
img.bild { display:block; max-width:100%; height:auto; }
details { margin:6px 0; }
details > summary { cursor:pointer; color:var(--sub); font-size:13px; }
details.loesung { border-left:3px solid var(--sol); padding-left:10px; }
details.loesung > summary { color:var(--sol); font-weight:600; }
details.text pre { white-space:pre-wrap; font:13px/1.45 ui-monospace, Menlo, monospace; background:var(--card);
  padding:10px; border-radius:6px; }
details.video { border:1px solid var(--line); border-left:3px solid var(--accent); border-radius:7px;
  background:var(--card); padding:7px 11px; }
details.video > summary { color:var(--ink); font-weight:600; list-style:none; }
details.video > summary::-webkit-details-marker { display:none; }
details.video[open] > summary .an { display:none; }
details.video:not([open]) > summary .zu { display:none; }
[id] { scroll-margin-top:14px; }
details.video video { width:100%; margin-top:8px; border-radius:5px; background:#000; }
button.player { margin:8px 0 2px; padding:5px 12px; font:inherit; font-size:13px; color:var(--ink);
  background:var(--bg); border:1px solid var(--line); border-radius:7px; cursor:pointer; }
a.extern { display:inline-block; margin:6px 0; color:var(--accent); }
.hinweis { color:var(--sub); font-size:13px; }
"""

SCRIPT = """
function oeffne(hash) {
  const ziel = hash && document.getElementById(hash.slice(1));
  if (!ziel) return;
  for (let e = ziel; e; e = e.parentElement) if (e.tagName === "DETAILS") e.open = true;
  ziel.scrollIntoView({ block: "start" });
}
window.addEventListener("hashchange", () => oeffne(location.hash));
window.addEventListener("load", () => oeffne(location.hash));
document.addEventListener("click", async (e) => {
  const knopf = e.target.closest("[data-player]");
  if (!knopf) return;
  knopf.closest("details").querySelector("video")?.pause();
  const antwort = await fetch(knopf.dataset.player, { method: "POST" }).catch(() => null);
  if (!antwort?.ok) knopf.textContent = "Video ließ sich nicht öffnen";
});
document.getElementById("suche").addEventListener("input", (e) => {
  const q = e.target.value.toLowerCase();
  document.querySelectorAll("nav a").forEach((a) => {
    a.style.display = !q || a.textContent.toLowerCase().includes(q) ? "" : "none";
  });
});
"""


def _name(chapter: Chapter) -> str:
    return " ".join(x for x in (chapter.nr, chapter.title) if x)


def load_course(slug: str) -> tuple[Course, dict[str, dict]]:
    """Kurs aus den gespeicherten Daten und die gespeicherten Kapitel-Rohantworten (ID -> Antwort)."""
    skeleton = store.load_raw(store.course_file(slug))
    if not skeleton:
        raise store.StoreError("Kurs noch nicht abgeglichen")
    course = parse.parse_course(skeleton)
    raws = {}
    for _column, chapter in course.walk():
        raw = store.load_raw(store.chapter_file(slug, chapter.id)) if chapter.has_content else None
        if raw is None:
            continue
        try:
            parse.parse_chapter(raw, chapter)
        except parse.FormatError:
            continue
        raws[chapter.id] = raw
    return course, raws


def page_html(slug: str, image_src: Callable[[Path], str], video_src: Callable[[str], str | None],
              player_src: Callable[[str], str] | None = None) -> str:
    """Die Kursseite als HTML. image_src(bilddatei) und video_src(vimeo_id) liefern die Adressen;
    video_src gibt None, wenn das Video nicht geladen ist (dann Link auf ecoreps).
    player_src(vimeo_id): Adresse, die das Video per POST in QuickTime öffnet (nur in StudyHub, sonst ohne Knopf)."""
    course, raws = load_course(slug)
    nav, body, current = [], [], None
    for column, chapter, parents in course.walk_paths():
        if column is not current:
            current = column
            nav.append(f'<div class="bereich">{escape(column.title)}</div>')
        indent = f' style="padding-left:{6 + 12 * len(parents)}px"'
        label = f'<span class="nr">{escape(chapter.nr)}</span>{escape(chapter.title)}'
        if not chapter.has_content:
            nav.append(f'<span class="gruppe"{indent}>{label}</span>')
        elif chapter.id not in raws:
            nav.append(f'<a class="leer" href="#k-{chapter.id}"{indent}>{label}</a>')
            body.append(_missing(course, column.title, chapter))
        else:
            nav.append(f'<a href="#k-{chapter.id}"{indent}>{label}</a>')
            body.append(_chapter(slug, course, column.title, chapter, image_src, video_src, player_src))
    return (
        '<!doctype html><html lang="de"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(course.title)} · ecoreps</title><style>{CSS}</style></head><body>"
        f'<nav><h1>{escape(course.title)}</h1><input id="suche" type="search" placeholder="Kapitel suchen" '
        f'aria-label="Kapitel suchen">{"".join(nav)}</nav><main>{"".join(body)}</main>'
        f"<script>{SCRIPT}</script></body></html>"
    )


def _missing(course: Course, column_title: str, chapter: Chapter) -> str:
    return (f'<section class="kapitel" id="k-{chapter.id}"><div class="crumb">{escape(course.title)} · '
            f'{escape(column_title)}</div><h2><span class="nr">{escape(chapter.nr)}</span>{escape(chapter.title)}'
            '</h2><p class="hinweis">Noch nicht abgeglichen.</p></section>')


def _chapter(slug, course, column_title, chapter, image_src, video_src, player_src=None) -> str:
    number, parts = 0, []
    for part in chapter.parts:
        html = []
        if part.kind in render.LABELS and part.kind != SOLUTION:
            html.append(f'<span class="label">{render.LABELS[part.kind]}</span>')
        if part.title and part.kind != SOLUTION:
            html.append(f"<h3>{escape(part.title)}</h3>")
        if part.image_url:
            image = store.image_file(slug, part.image_url, store.image_suffix(part.image_url))
            if image.is_file():
                html.append(f'<img class="bild" loading="lazy" alt="" src="{escape(image_src(image), quote=True)}">')
                text = transcribe.cached(image)
                if text:
                    html.append(f'<details class="text"><summary>Text</summary><pre>{escape(text)}</pre></details>')
            else:
                html.append('<p class="hinweis">Bild noch nicht geladen.</p>')
        for video in part.videos:
            number += 1
            html.append(_video(video, number, chapter, video_src, player_src))
        inner = "".join(html)
        if part.kind == SOLUTION:
            title = escape(part.title or "Lösung")
            inner = f'<details class="loesung"><summary>{title}</summary>{inner}</details>'
        parts.append(f'<div class="teil">{inner}</div>')
    meta = [f"{number} Video{'s' if number != 1 else ''}" if number else "",
            render.duration_text(chapter.videos_duration)]
    return (f'<section class="kapitel" id="k-{chapter.id}"><div class="crumb">{escape(course.title)} · '
            f'{escape(column_title)}</div><h2><span class="nr">{escape(chapter.nr)}</span>{escape(chapter.title)}</h2>'
            f'<div class="meta">{escape(" · ".join(m for m in meta if m))}</div>{"".join(parts)}</section>')


def _video(video, number: int, chapter: Chapter, video_src, player_src=None) -> str:
    title = escape(video.title or f"Video {number}")
    length = render.duration_text(video.duration)
    summary = f"{title}" + (f" · {length}" if length else "")
    src = video_src(video.vimeo_id)
    if src:
        player = (f'<button class="player" data-player="{escape(player_src(video.vimeo_id), quote=True)}">'
                  'In QuickTime öffnen</button>') if player_src else ""
        return (f'<details class="video" id="v-{video.vimeo_id}"><summary><span class="an">▶</span>'
                f'<span class="zu">▼</span> {summary}</summary>'
                f'<video controls preload="none" src="{escape(src, quote=True)}"></video>{player}</details>')
    return (f'<div id="v-{video.vimeo_id}"><a class="extern" href="{escape(chapter.url, quote=True)}" '
            f'target="_blank" rel="noopener">▶ {summary} · bei ecoreps ansehen</a></div>')


def local_video(slug: str, vimeo_id: str) -> Path | None:
    """Geladene Videodatei oder None (nicht geladen, gelöscht, kein Zielordner)."""
    try:
        return videos.video_path(videos.video_url(slug, vimeo_id))
    except store.StoreError:
        return None


def local_videos(slug: str) -> list[dict]:
    """Geladene Videos eines Kurses für die Oberfläche, gegliedert wie die Ordner: [{id, titel, bereich}]."""
    folder = store.course_folders().get(slug)
    if not folder:
        return []
    try:
        root = store.video_root(folder)
    except store.StoreError:  # kein Zielordner
        return []
    found = []
    for vimeo_id, entry in store.load_video_index(slug).items():
        path = Path(entry["datei"])
        if (root / path).is_file():
            found.append({"id": vimeo_id, "titel": path.stem, "bereich": " › ".join(path.parent.parts[1:]),
                          "datei": entry["datei"]})
    found.sort(key=lambda v: v.pop("datei"))
    return found


def image_by_name(slug: str, name: str) -> Path:
    """Gespeichertes Abschnittsbild nach Dateiname (Hash + Endung), nur aus dem Bildordner des Kurses."""
    if not re.fullmatch(r"[0-9a-f]{64}\.[a-z0-9]{2,5}", name):
        raise store.StoreError("Ungültiger Bildname")
    path = store.image_file(slug, "x", ".png").with_name(name)
    if not path.is_file():
        raise store.StoreError("Bild nicht gefunden")
    return path


def write_site(slug: str, course_folder: str) -> str:
    """Schreibt die Kursseite als Datei in den Zielordner; liefert ihren Pfad relativ zum Kursordner."""
    root = store.video_root(course_folder)
    images = root / IMAGE_DIR
    videos = store.load_video_index(slug)

    def image_src(path: Path) -> str:
        target = images / path.name
        if not target.is_file() or target.stat().st_size != path.stat().st_size:
            images.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        return f"{IMAGE_DIR}/{quote(path.name)}"

    def video_src(vimeo_id: str) -> str | None:
        entry = videos.get(vimeo_id)
        if not entry or not (root / entry["datei"]).is_file():
            return None
        return quote(entry["datei"])

    html = page_html(slug, image_src, video_src)
    path = root / FILE_NAME
    tmp = path.with_name(f".{FILE_NAME}.tmp")
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(path)
    core.log(f"ecoreps: Kursseite {course_folder}/ecoreps/{FILE_NAME} geschrieben")
    return f"ecoreps/{FILE_NAME}"
