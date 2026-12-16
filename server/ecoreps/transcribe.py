"""Abschrift der ecoreps-Abschnittsbilder durch Claude: Markdown mit Formeln in LaTeX.

ecoreps liefert den Kapitelinhalt nur als Bilder. Claude liest jedes Bild genau einmal (über das
Claude-Abo, wie gescannte PDFs in markdown_docs.py) und schreibt es ab. Die Abschrift wird je Bild
zwischengespeichert (<Datenordner>/ecoreps/<kürzel>/text/<bild>.md) und dient als
- unsichtbare Textebene im PDF (durchsuchbar, kopierbar),
- Markdown-Fassung des Kapitels für Suche, Chat, MCP und Projektpaket.
Das Originalbild bleibt im PDF maßgeblich: Abschreibfehler in Formeln sind möglich.
"""

from collections.abc import Callable
from pathlib import Path

import claude_cli
from ecoreps import store
from ecoreps.model import SOLUTION, TASK, Chapter

SYSTEM = (
    "Du schreibst Lernmaterial aus Bildern wortgetreu ab. Gib nur wieder, was im Bild steht: nichts weglassen, "
    "nichts ergänzen, nicht zusammenfassen, nicht korrigieren. Ausgabe in Markdown: Überschriften als ###, "
    "Aufzählungen als Listen, Tabellen als Markdown-Tabellen, Formeln in LaTeX ($…$ im Text, $$…$$ abgesetzt). "
    "Kästen wie „Merke“, „Beispiel“ oder „Notation“ als Zitat mit fettem Titel (> **Merke:** …). "
    "Grafiken und Diagramme in einem Satz in [eckigen Klammern] beschreiben."
)
SCHEMA = {
    "type": "object",
    "properties": {"abschriften": {"type": "array", "items": {
        "type": "object",
        "properties": {"datei": {"type": "string"}, "markdown": {"type": "string"}},
        "required": ["datei", "markdown"],
    }}},
    "required": ["abschriften"],
}
LABELS = {TASK: "Aufgabe", SOLUTION: "Lösung"}


class TranscribeError(Exception):
    pass


class AbortError(TranscribeError):
    """Abschrift unmöglich (Claude nicht angemeldet): Abgleich anhalten statt jedes Kapitel scheitern lassen."""


def needs_login(error: Exception) -> bool:
    return "angemeldet" in str(error) or "nicht installiert" in str(error)


def text_file(image: Path) -> Path:
    """Abschrift liegt neben den Bildern: <kürzel>/text/<bildname>.md."""
    return image.parent.parent / "text" / f"{image.stem}.md"


def cached(image: Path) -> str | None:
    try:
        return text_file(image).read_text(encoding="utf-8")
    except OSError:
        return None


def ready() -> bool:
    status = claude_cli.status()
    return bool(status["installed"] and status["logged_in"])


def transcribe(images: list[Path], model: str, runner: Callable = claude_cli.run) -> dict[Path, str]:
    """Schreibt die noch nicht abgeschriebenen Bilder in einer Anfrage ab. Liefert Abschriften aller Bilder."""
    result = {image: text for image in images if (text := cached(image)) is not None}
    missing = [image for image in images if image not in result]
    if not missing:
        return result
    folder = missing[0].parent
    if any(image.parent != folder for image in missing):
        raise TranscribeError("Bilder liegen in verschiedenen Ordnern")
    names = "\n".join(f"- {image.name}" for image in missing)
    prompt = (f"Lies mit dem Werkzeug Read nacheinander diese Bilder im Ordner „{folder}“ und schreibe jedes "
              f"vollständig ab:\n{names}\nGib für jedes Bild seinen Dateinamen unter „datei“ und die Abschrift "
              f"unter „markdown“ zurück.")
    try:
        answer = runner(prompt, SYSTEM, model, schema=SCHEMA, read_dirs=[folder], max_turns=len(missing) + 3)
    except claude_cli.CLIError as error:
        raise TranscribeError(str(error)) from None
    by_name = {image.name: image for image in missing}
    for entry in answer["output"].get("abschriften", []) if isinstance(answer["output"], dict) else []:
        image = by_name.get(str(entry.get("datei", "")).strip())
        text = str(entry.get("markdown", "")).strip()
        if image is None or not text:
            continue
        target = text_file(image)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + "\n", encoding="utf-8")
        result[image] = text + "\n"
    if any(image not in result for image in missing):
        raise TranscribeError(f"Claude hat {sum(i not in result for i in missing)} Bild(er) nicht abgeschrieben")
    return result


def chapter_markdown(course_title: str, column_title: str, chapter: Chapter, texts: dict[str, str]) -> str:
    """Markdown-Fassung eines Kapitels aus den Abschriften (texts: Abschnitts-ID -> Abschrift).
    Videos stehen als Zeile mit Titel, Länge und Link dort, wo sie im Kapitel stehen."""
    from ecoreps.render import duration_text

    lines = [f"# {' '.join(x for x in (chapter.nr, chapter.title) if x)}", "",
             f"Quelle: ecoreps · {course_title} · {column_title} · {chapter.url}", ""]
    number = 0
    for part in chapter.parts:
        heading = " · ".join(x for x in (LABELS.get(part.kind, ""), part.title) if x)
        if heading:
            lines += [f"## {heading}", ""]
        text = texts.get(part.id)
        if text:
            lines += [text.strip(), ""]
        elif part.image_url:
            lines += ["[Abschnitt noch nicht abgeschrieben]", ""]
        for video in part.videos:
            number += 1
            length = duration_text(video.duration)
            lines += [f"▶ {video.title or f'Video {number}'}{f' ({length})' if length else ''}: {chapter.url}", ""]
    return "\n".join(lines).rstrip() + "\n"


def image_paths(slug: str, chapter: Chapter, suffix: Callable[[str], str]) -> dict[str, Path]:
    """Abschnitts-ID -> lokale Bilddatei (nur vorhandene)."""
    paths = {}
    for part in chapter.parts:
        if part.image_url:
            path = store.image_file(slug, part.image_url, suffix(part.image_url))
            if path.is_file():
                paths[part.id] = path
    return paths
