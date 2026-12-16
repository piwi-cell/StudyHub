"""Druckvorlage: ein ecoreps-Kapitel als eigenständiges HTML für die PDF-Erzeugung.

Gesetzt wird nur, was zum Lernen gehört: Kapitelkopf, die Abschnittsbilder in der Reihenfolge der
Schnittstelle und je Video eine Karte direkt unter seinem Abschnitt. Navigation, Kommentare,
Bewertungsblöcke, Lernhilfe und Linklisten kommen im Datenmodell gar nicht vor. URLs stehen nur in
Links und QR-Codes, nie als Text auf der Seite.
"""

from collections.abc import Callable
from html import escape

from ecoreps.model import SOLUTION, TASK, Chapter, Part, Video

TEMPLATE_VERSION = 3  # erhöhen, wenn sich die Vorlage ändert: Kapitel werden dann neu gesetzt
SOLUTIONS_INLINE, SOLUTIONS_END = "inline", "ende"
LABELS = {TASK: "Aufgabe", SOLUTION: "Lösung"}

CSS = """
@page { size: A4; margin: 14mm 13mm 16mm; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font: 10.5pt/1.45 -apple-system, "Helvetica Neue", Helvetica, Arial, sans-serif; color: #1d1f23; }
header { border-bottom: 1.5pt solid #1f9d6b; padding-bottom: 6pt; margin-bottom: 12pt; }
header .crumb { font-size: 8.5pt; color: #6b7078; letter-spacing: .02em; }
header h1 { font-size: 17pt; line-height: 1.2; margin: 3pt 0 0; }
header h1 .nr { color: #1f9d6b; font-variant-numeric: tabular-nums; margin-right: 6pt; }
header .meta { font-size: 8.5pt; color: #6b7078; margin-top: 3pt; }
section.part { margin: 0 0 10pt; break-inside: avoid; }  /* passt ein Abschnitt auf eine Seite, nie zerteilen */
section.part h2 { font-size: 11pt; margin: 0 0 4pt; break-after: avoid; }
section.part .label { display: inline-block; font-size: 7.5pt; font-weight: 600; text-transform: uppercase;
  letter-spacing: .06em; color: #1f9d6b; border: .75pt solid #1f9d6b; border-radius: 3pt; padding: 0 4pt;
  margin-bottom: 4pt; }
section.loesung .label { color: #6a5acd; border-color: #6a5acd; }
section.part .bild { position: relative; }
section.part img { display: block; width: 100%; height: auto; }
/* Abschrift als unsichtbare Textebene über dem Bild: durchsuchbar und kopierbar, sichtbar bleibt das Bild */
section.part .abschrift { position: absolute; inset: 0; overflow: hidden; color: transparent; font-size: 2px;
  line-height: 1; white-space: pre-wrap; }
h2.solutions { font-size: 13pt; margin: 16pt 0 8pt; padding-top: 6pt; border-top: .75pt solid #d5d8dd;
  break-before: page; }
a.video { display: flex; align-items: center; gap: 10pt; margin: 6pt 0 10pt; padding: 7pt 10pt;
  border: .75pt solid #d5d8dd; border-left: 3pt solid #1f9d6b; border-radius: 5pt; background: #f6f8f7;
  color: inherit; text-decoration: none; break-inside: avoid; }
a.video .play { flex: none; width: 22pt; height: 22pt; border-radius: 50%; background: #1f9d6b;
  display: flex; align-items: center; justify-content: center; }
a.video .play svg { width: 9pt; height: 9pt; margin-left: 1.5pt; fill: #fff; }
a.video .text { flex: 1; min-width: 0; }
a.video .title { font-weight: 600; }
a.video .sub { font-size: 8.5pt; color: #6b7078; }
a.video .qr { flex: none; width: 48pt; height: 48pt; }
a.video .qr svg { width: 100%; height: 100%; }
"""
PLAY = '<svg viewBox="0 0 10 12" aria-hidden="true"><path d="M0 0 L10 6 L0 12 Z"/></svg>'


def duration_text(seconds: int) -> str:
    """341 -> "5:41", 3725 -> "1:02:05"."""
    if seconds <= 0:
        return ""
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _video_card(video: Video, number: int, link: str, qr: Callable[[str], str] | None, qr_url: str) -> str:
    title = video.title or f"Video {number}"
    local = not link.startswith(("http:", "https:"))
    sub = " · ".join(x for x in (duration_text(video.duration), "Video öffnen" if local else "Video ansehen") if x)
    code = f'<span class="qr">{qr(qr_url)}</span>' if qr else ""
    return (f'<a class="video" href="{escape(link, quote=True)}"><span class="play">{PLAY}</span>'
            f'<span class="text"><span class="title">{escape(title)}</span><br>'
            f'<span class="sub">{escape(sub)}</span></span>{code}</a>')


def _part(part: Part, image_src: Callable[[Part], str], video_html: list[str], text: str = "") -> str:
    label = f'<span class="label">{LABELS[part.kind]}</span>' if part.kind in LABELS else ""
    heading = f"<h2>{escape(part.title)}</h2>" if part.title else ""
    src = image_src(part) if part.image_url else ""
    layer = f'<div class="abschrift">{escape(text)}</div>' if text else ""
    image = f'<div class="bild"><img src="{escape(src, quote=True)}" alt="">{layer}</div>' if src else ""
    return f'<section class="part {part.kind}">{label}{heading}{image}{"".join(video_html)}</section>'


def chapter_html(course_title: str, column_title: str, chapter: Chapter, image_src: Callable[[Part], str],
                 video_link: Callable[[Video], str] | None = None, qr: Callable[[str], str] | None = None,
                 solutions: str = SOLUTIONS_INLINE, texts: dict[str, str] | None = None) -> str:
    """Vollständiges HTML-Dokument eines Kapitels.

    image_src(part): Adresse des Abschnittsbilds (lokale Datei oder data:-URL).
    video_link(video): Ziel der Videokarte, z. B. das heruntergeladene Video (studyhub://video/…); Standard ist die
        ecoreps-Kapitelseite, weil das Video dort eingebettet ist (Vimeo spielt es nur dort ab).
    qr(url): SVG-Code eines QR-Codes für die Karte, oder None für Karten ohne QR. Eine lokale Datei kann
        ein anderes Gerät nicht öffnen; bei lokalen Links zeigt der QR-Code auf die ecoreps-Kapitelseite.
    solutions: "inline" (Lösung unter der Aufgabe) oder "ende" (alle Lösungen gesammelt am Kapitelende).
    texts: Abschrift je Abschnitts-ID; wird als unsichtbare Textebene über das Bild gelegt.
    """
    if solutions not in (SOLUTIONS_INLINE, SOLUTIONS_END):
        raise ValueError(f"Unbekannte Einstellung für Lösungen: {solutions}")
    link = video_link or (lambda _video: chapter.url)
    number, body, tail = 0, [], []
    for part in chapter.parts:
        cards = []
        for video in part.videos:
            number += 1
            target = link(video)
            cards.append(_video_card(video, number, target, qr,
                                     target if target.startswith(("http:", "https:")) else chapter.url))
        html = _part(part, image_src, cards, (texts or {}).get(part.id, ""))
        (tail if solutions == SOLUTIONS_END and part.kind == SOLUTION else body).append(html)
    if tail:
        body.append('<h2 class="solutions">Lösungen</h2>' + "".join(tail))
    meta = [f"{number} Video{'s' if number != 1 else ''}" if number else "",
            duration_text(chapter.videos_duration)]
    nr = f'<span class="nr">{escape(chapter.nr)}</span>' if chapter.nr else ""
    return (
        '<!doctype html><html lang="de"><head><meta charset="utf-8">'
        f'<meta name="studyhub-vorlage" content="ecoreps-{TEMPLATE_VERSION}">'
        f"<title>{escape(' '.join(x for x in (chapter.nr, chapter.title) if x))}</title>"
        f"<style>{CSS}</style></head><body>"
        f'<header><div class="crumb">{escape(course_title)} · {escape(column_title)}</div>'
        f"<h1>{nr}{escape(chapter.title)}</h1>"
        f'<div class="meta">{escape(" · ".join(m for m in meta if m))}</div></header>'
        f"{''.join(body)}</body></html>"
    )
