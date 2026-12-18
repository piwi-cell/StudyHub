"""Kursseite: ein ecoreps-Kurs als eine HTML-Seite zum Lernen am Rechner, mit Videos auf der Seite.

Gebaut wird nur aus gespeicherten Daten (Kursstruktur, Kapitel-Rohantworten, Bilder, Abschriften, geladene
Videos), ohne Netz. Dieselbe Seite gibt es zweimal:
- als Datei <Zielordner>/<Kurs>/ecoreps/Kursseite.html mit den Bildern in Kursseite-Bilder/ (Doppelklick,
  jeder Browser, ohne StudyHub; Videos über relative Pfade nach Videos/). Wie die Videos nicht im Spiegel,
  also nie auf dem Tablet.
- im Kurs-Tab „ecoreps“ der App, mit Bildern und Videos über die lokale API (page_html mit anderen Adressen).

Anker: #k-<kapitel-id> für Kapitel, #v-<vimeo-id> für Videos (klappt das Video auf und springt hin).
"""

import json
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
nav .kopf { position:sticky; top:-14px; z-index:1; background:var(--side); margin:-14px 0 0; padding:14px 0 2px; }
nav h1 { font-size:16px; margin:0 6px 8px; }
.balken { height:6px; border-radius:3px; background:var(--line); overflow:hidden; margin:0 6px 4px; }
.balken i { display:block; height:100%; width:0; background:var(--accent); transition:width .2s; }
#stand { font-size:12px; color:var(--sub); margin:0 6px 8px; }
nav input { width:100%; padding:6px 9px; border:1px solid var(--line); border-radius:7px; background:var(--bg);
  color:var(--ink); margin-bottom:10px; font:inherit; }
nav details { margin:0; }
nav summary { display:flex; align-items:baseline; list-style:none; color:inherit; font-size:inherit;
  border-radius:6px; }
nav summary::-webkit-details-marker { display:none; }
nav summary:hover { background:var(--line); }
nav summary::before { content:"›"; flex:none; width:12px; text-align:center; color:var(--sub); }
nav details[open] > summary::before { transform:rotate(90deg); }
nav summary > :first-child { flex:1; }
nav .zahl { font-size:11px; font-weight:400; color:var(--sub); padding-right:6px; letter-spacing:0; }
nav .zeile { display:flex; align-items:center; }
nav .zeile a { flex:1; min-width:0; }
nav .unter { padding-left:12px; }
nav button.haken { flex:none; width:16px; height:16px; margin-left:4px; padding:0; border:1.5px solid var(--sub);
  border-radius:50%; background:none; color:#fff; font:700 10px/1 sans-serif; cursor:pointer; }
button.haken[aria-pressed=true] { background:var(--accent); border-color:var(--accent); }
button.haken[aria-pressed=true]::before { content:"✓"; }
nav .zeile.fertig a { color:var(--sub); }
section.kapitel .titel { display:flex; flex-wrap:wrap; align-items:center; gap:4px 12px; position:sticky; top:0;
  z-index:1; background:var(--bg); padding:6px 0; }
.knoepfe { display:flex; flex-wrap:wrap; gap:6px; }
section.kapitel .titel h2 { flex:1 1 240px; min-width:0; overflow-wrap:anywhere; }
button.fertig, button.schritt { padding:5px 12px; font:inherit; font-size:13px; color:var(--ink); background:var(--bg);
  border:1px solid var(--line); border-radius:7px; cursor:pointer; white-space:nowrap; }
button.schritt:disabled { opacity:.4; cursor:default; }
button.fertig[aria-pressed=true] { background:var(--accent); border-color:var(--accent); color:#fff; }
nav .bereich { font-weight:600; color:var(--sub); text-transform:uppercase; font-size:11px; letter-spacing:.05em;
  margin:14px 6px 4px; }
nav a, nav span.gruppe { display:block; padding:3px 6px; border-radius:6px; color:inherit; text-decoration:none; }
nav a:hover { background:var(--line); }
nav a.leer { color:var(--sub); }
nav .nr { color:var(--accent); font-variant-numeric:tabular-nums; margin-right:5px; }
main { flex:1; min-width:0; padding:20px 36px 80vh; }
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
[id] { scroll-margin-top:64px; } /* unter dem stehenden Kapitelkopf */
section.kapitel { scroll-margin-top:0; }
details.video video { width:100%; max-height:80vh; margin-top:8px; border-radius:5px; background:#000; }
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
  halte = { ziel, bis: Date.now() + 3000 };
}
// Bilder laden erst beim Hinscrollen und schieben den Text dann weiter: kurz auf dem Sprungziel bleiben
let halte = null;
document.addEventListener("load", () => {
  if (halte && Date.now() < halte.bis) halte.ziel.scrollIntoView({ block: "start" });
}, true);
["wheel", "touchstart", "pointerdown", "keydown"].forEach((art) =>
  window.addEventListener(art, () => { halte = null; }, { capture: true, passive: true }));

// Weiter und Zurück je Kapitel; Tasten N, P und E (erledigt) für das Kapitel oben im Bild
const kapitel = [...document.querySelectorAll("section.kapitel")];
function schritt(von, um) {
  const ziel = kapitel[kapitel.indexOf(von) + um];
  if (!ziel) return;
  try { history.replaceState(null, "", `#${ziel.id}`); } catch { /* nur die Adresse */ }
  oeffne(`#${ziel.id}`);
}
document.querySelectorAll("button.schritt").forEach((k) => {
  const von = k.closest("section"), um = Number(k.dataset.um);
  k.disabled = !kapitel[kapitel.indexOf(von) + um];
  k.addEventListener("click", () => schritt(von, um));
});
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || e.target.closest("input, video")) return;
  const taste = e.key.toLowerCase();
  if (!["n", "p", "e"].includes(taste) || !kapitel.length) return;
  const jetzt = kapitel.findLast((k) => k.getBoundingClientRect().top <= 80) || kapitel[0];
  if (taste === "e") jetzt.querySelector(".fertig").click();
  else schritt(jetzt, taste === "n" ? 1 : -1);
});
window.addEventListener("hashchange", () => oeffne(location.hash));
window.addEventListener("load", () => oeffne(location.hash));
document.addEventListener("click", async (e) => {
  const knopf = e.target.closest("[data-player]");
  if (!knopf) return;
  knopf.closest("details").querySelector("video")?.pause();
  const antwort = await fetch(knopf.dataset.player, { method: "POST" }).catch(() => null);
  if (!antwort?.ok) knopf.textContent = "Video ließ sich nicht öffnen";
});

// Seiten über die volle Breite, auch auf großen Bildschirmen; kleine Einzelbilder nicht aufblasen
const breit = (b) => { if (b.matches?.("img.bild") && b.naturalWidth > 1200) b.style.width = "100%"; };
document.addEventListener("load", (e) => breit(e.target), true);
document.querySelectorAll("img.bild").forEach(breit);

// Lernstand: abgehakte Kapitel und eingeklappte Themen. Mit Adresse (STAND.src) speichert StudyHub, sonst (Datei
// im Browser) dieser Browser; dort gilt der beim Schreiben der Datei mitgegebene Stand als Anfang.
const gruppen = [...document.querySelectorAll("nav details")];
const lies = (art) => { try { return JSON.parse(localStorage.getItem(STAND.key + art)) || []; } catch { return []; } };
const menge = (art, weg) => {
  const s = new Set(STAND[art]);
  if (!STAND.src) { lies(art).forEach((x) => s.add(x)); lies(weg).forEach((x) => s.delete(x)); }
  return s;
};
const erledigt = menge("done", "undone"), zu = menge("zu", "auf");
async function merke(art, id, an) {
  if (STAND.src) {
    const ziel = `${STAND.src}&art=${art === "done" ? "erledigt" : "zu"}&id=${encodeURIComponent(id)}&an=${an}`;
    return Boolean((await fetch(ziel, { method: "POST" }).catch(() => null))?.ok);
  }
  try {
    const weg = art === "done" ? "undone" : "auf";
    for (const [name, drin] of [[art, an], [weg, !an]]) {
      const s = new Set(lies(name));
      drin ? s.add(id) : s.delete(id);
      localStorage.setItem(STAND.key + name, JSON.stringify([...s]));
    }
    return true;
  } catch { return false; }
}
function zeigeStand() {
  document.querySelectorAll("[data-fertig]").forEach((k) => {
    const an = erledigt.has(k.dataset.fertig);
    k.setAttribute("aria-pressed", an);
    if (k.matches(".fertig")) k.textContent = an ? "✓ Erledigt" : "Als erledigt markieren";
    else k.parentElement.classList.toggle("fertig", an);
  });
  const zaehle = (e) => {
    const alle = [...e.querySelectorAll("button.haken")];
    return [alle.filter((k) => erledigt.has(k.dataset.fertig)).length, alle.length];
  };
  gruppen.forEach((d) => { d.querySelector(".zahl").textContent = zaehle(d).join("/"); });
  const [fertig, alle] = zaehle(document.querySelector("nav"));
  const prozent = alle ? Math.round(100 * fertig / alle) : 0;
  document.querySelector(".balken i").style.width = `${prozent}%`;
  document.getElementById("stand").textContent = `${fertig} von ${alle} Kapiteln erledigt · ${prozent} %`;
}
document.addEventListener("click", async (e) => {
  const knopf = e.target.closest("[data-fertig]");
  if (!knopf) return;
  e.preventDefault(); // im Kopf eines Themas: nicht auch auf- oder zuklappen
  const id = knopf.dataset.fertig, an = !erledigt.has(id);
  an ? erledigt.add(id) : erledigt.delete(id);
  zeigeStand();
  if (await merke("done", id, an)) return;
  an ? erledigt.delete(id) : erledigt.add(id);
  zeigeStand();
  document.getElementById("stand").textContent = "Ließ sich nicht speichern";
});
const suche = document.getElementById("suche");
const klappe = () => gruppen.forEach((d) => { d.open = !zu.has(d.dataset.gruppe); });
gruppen.forEach((d) => d.querySelector("summary").addEventListener("click", (e) => {
  if (e.target.closest("a, button") || suche.value) return;
  const id = d.dataset.gruppe, an = d.open; // vor dem Umschalten: offen heißt, es klappt jetzt zu
  an ? zu.add(id) : zu.delete(id);
  merke("zu", id, an);
}));
suche.addEventListener("input", () => {
  const q = suche.value.toLowerCase();
  document.querySelectorAll("nav .zeile").forEach((z) => {
    z.style.display = !q || z.textContent.toLowerCase().includes(q) ? "" : "none";
  });
  gruppen.forEach((d) => {
    const treffer = !q || [...d.querySelectorAll(".zeile")].some((z) => z.style.display !== "none");
    d.style.display = treffer ? "" : "none";
    if (q) d.open = true;
  });
  if (!q) klappe();
});
klappe();
zeigeStand();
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
              player_src: Callable[[str], str] | None = None, progress_src: str | None = None) -> str:
    """Die Kursseite als HTML. image_src(bilddatei) und video_src(vimeo_id) liefern die Adressen;
    video_src gibt None, wenn das Video nicht geladen ist (dann Link auf ecoreps).
    player_src(vimeo_id): Adresse, die das Video per POST in QuickTime öffnet (nur in StudyHub, sonst ohne Knopf).
    progress_src: Adresse (mit Abfrageteil), die Haken und Einklappen per POST speichert; None: im Browser."""
    course, raws = load_course(slug)
    saved = store.progress(slug)
    state = json.dumps({"src": progress_src, "key": f"ecodl:{slug}:", "done": saved["erledigt"], "zu": saved["zu"]})
    body = []
    for column, chapter in course.walk():
        if not chapter.has_content:
            continue
        if chapter.id not in raws:
            body.append(_missing(course, column.title, chapter))
        else:
            body.append(_chapter(slug, course, column.title, chapter, image_src, video_src, player_src))
    nav = [_group(f"b-{column.position}", f'<span class="bereich">{escape(column.title)}</span>',
                  "".join(_nav(chapter, raws) for chapter in column.chapters)) for column in course.columns]
    return (
        '<!doctype html><html lang="de"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(course.title)} · ecoreps</title><style>{CSS}</style></head><body>"
        f'<nav><div class="kopf"><h1>{escape(course.title)}</h1><div class="balken"><i></i></div><div id="stand"></div>'
        '<input id="suche" type="search" placeholder="Kapitel suchen" aria-label="Kapitel suchen"></div>'
        f'{"".join(nav)}</nav><main>{"".join(body)}</main>'
        f"<script>const STAND = {state.replace('<', chr(92) + 'u003c')};{SCRIPT}</script></body></html>"
    )


def _group(key: str, label: str, inner: str) -> str:
    """Einklappbarer Punkt im Verzeichnis; die Zahl (erledigt/alle) setzt das Skript."""
    return (f'<details open data-gruppe="{key}"><summary>{label}<span class="zahl"></span></summary>'
            f'<div class="unter">{inner}</div></details>')


def _nav(chapter: Chapter, raws: dict) -> str:
    """Kapitel im Verzeichnis mit Haken; Themen mit Unterkapiteln einklappbar."""
    label = f'<span class="nr">{escape(chapter.nr)}</span>{escape(chapter.title)}'
    if chapter.has_content:
        empty = "" if chapter.id in raws else ' class="leer"'
        name = escape(f"{_name(chapter)} erledigt", quote=True)
        row = (f'<span class="zeile"><button class="haken" data-fertig="{chapter.id}" aria-label="{name}"></button>'
               f'<a{empty} href="#k-{chapter.id}">{label}</a></span>')
    else:
        row = f'<span class="gruppe">{label}</span>'
    if not chapter.children:
        return row
    return _group(chapter.id, row, "".join(_nav(child, raws) for child in chapter.children))


def _buttons(chapter: Chapter) -> str:
    return ('<div class="knoepfe"><button class="schritt" data-um="-1" title="Vorheriges Kapitel (P)">‹ Zurück</button>'
            f'<button class="fertig" data-fertig="{chapter.id}" title="Taste E">Als erledigt markieren</button>'
            '<button class="schritt" data-um="1" title="Nächstes Kapitel (N)">Weiter ›</button></div>')


def _title(chapter: Chapter) -> str:
    return (f'<div class="titel"><h2><span class="nr">{escape(chapter.nr)}</span>{escape(chapter.title)}</h2>'
            f'{_buttons(chapter)}</div>')


def _missing(course: Course, column_title: str, chapter: Chapter) -> str:
    return (f'<section class="kapitel" id="k-{chapter.id}"><div class="crumb">{escape(course.title)} · '
            f'{escape(column_title)}</div>{_title(chapter)}<p class="hinweis">Noch nicht abgeglichen.</p></section>')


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
            f'{escape(column_title)}</div>{_title(chapter)}'
            f'<div class="meta">{escape(" · ".join(m for m in meta if m))}</div>{"".join(parts)}'
            f'{_buttons(chapter)}</section>')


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
