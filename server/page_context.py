"""Material zu einer Seite eines Dokuments für KI-Anfragen: Text der umliegenden Seiten und Seiten als Bild.

Gemeinsamer Kerndienst für die Bausteine `chat` (Tab „Fragen“ im Reader) und `reader` („Teste mich“). Die Seite als Bild
macht Formeln, Grafiken und gescannte Folien lesbar, die in der Textfassung fehlen.
"""

import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import ai
import markdown_docs
import page_images

MODEL = "claude-sonnet-5-5"  # kurze Fragen neben der Vorlesung: Sonnet statt Standard Opus (Michael 19.12.)
PAGE = re.compile(r"^## Seite (\d+)[ \t]*$", re.M)


class PageMissing(ai.AIError):
    """Die gefragte Seite gibt es im Dokument nicht."""


@dataclass(frozen=True)
class PageContext:
    text: str  # „## Seite n“-Blöcke, bei gescannten Dokumenten leer
    images: list[tuple[int, bytes]]  # (Seite, JPEG), die gefragte Seite zuletzt
    total: int | None  # Seitenzahl, None wenn unbekannt
    scanned: bool


def model_for(provider: str, chosen: str | None) -> str | None:
    """Bei Claude (Abo oder API) immer Sonnet; andere Anbieter behalten das in den Einstellungen gewählte Modell."""
    return MODEL if provider in (ai.CLAUDE_ABO, "claude") else chosen


def split_pages(material: str) -> dict[int, str]:
    """Seitennummer → Text der Seite (ohne Überschrift)."""
    parts = PAGE.split(material)  # [Vorspann, "1", Text, "2", Text, …]
    return {int(parts[i]): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def around(pages: dict[int, str], page: int, limit: int) -> str:
    """Text rund um `page`: die Seite selbst, dann abwechselnd davor und danach, bis `limit` Zeichen erreicht sind."""
    chosen, size = [], 0
    for number in sorted(pages, key=lambda n: (abs(n - page), n)):
        block = f"## Seite {number}\n{pages[number]}\n"
        if chosen and size + len(block) > limit:
            break
        chosen.append((number, block[:limit]))
        size += len(block)
    return "\n".join(block for _, block in sorted(chosen))


def images(path: Path, page: int, before: int = 0) -> tuple[int, list[tuple[int, bytes]]]:
    """(Seitenzahl, Bilder der Seiten page-before bis page). Fehler als AIError mit verständlichem Text."""
    first = max(1, page - before)
    try:
        total, found = page_images.pdf_pages(path, first, page - first + 1)
    except page_images.PageImageError as error:
        raise ai.AIError(str(error)) from None
    if page > total:
        raise PageMissing(f"Seite {page} gibt es nicht, das Dokument hat {total} Seiten")
    return total, list(enumerate(found, first))


def build(path: Path, relative: str, page: int, provider: str, limit: int, scan_before: int = 1) -> PageContext:
    """Kontext zu `page`. PDFs: Seite als Bild (gescannt auch die Seiten davor), dazu der Text der Umgebung.
    Kann der Anbieter keine Bilder lesen oder lässt sich keins erzeugen, bleibt der Text; ohne beides ein AIError."""
    material, art = markdown_docs.ensure(path, relative)
    scanned = art == "gescannt"
    pages = {} if scanned else split_pages(material)
    total, shots, problem = None, [], ""
    if path.suffix.lower() == ".pdf":
        if provider == "gemma":
            problem = "Gemma kann keine Seiten als Bild lesen."
        else:
            try:
                total, shots = images(path, page, scan_before if scanned else 0)
            except PageMissing:
                raise
            except ai.AIError as error:
                problem = str(error)
    if not shots and not pages:
        raise ai.AIError("Dieses Dokument ist gescannt und hat noch keine Textfassung. "
                         + (problem or "Es lässt sich nicht als Bild lesen."))
    if not shots and page > max(pages):
        raise PageMissing(f"Seite {page} gibt es nicht, das Dokument hat {max(pages)} Seiten")
    return PageContext(around(pages, page, limit) if pages else "", shots,
                       total or max(pages, default=0) or None, scanned)


@contextmanager
def image_files(shots: list[tuple[int, bytes]]) -> Iterator[tuple[list[Path], str]]:
    """Seitenbilder als Dateien, nur für die Dauer der Anfrage: (Dateien, Satz für den Prompt)."""
    with tempfile.TemporaryDirectory(prefix="studyhub-seite-") as folder:
        files = []
        for number, data in shots:
            file = Path(folder) / f"seite-{number}.jpg"
            file.write_bytes(data)
            files.append(file)
        shown = ", ".join(f"Bild {i} = Seite {n}" for i, (n, _) in enumerate(shots, 1))
        yield files, f"Mitgegebene Seitenbilder: {shown}.\n\n"


def complete(provider: str, system: str, prompt: str, schema: dict, model: str | None,
             shots: list[tuple[int, bytes]]) -> dict:
    """KI-Anfrage mit oder ohne Seitenbilder. Die Bilder liegen nur für die Dauer der Anfrage in einem Temp-Ordner."""
    if not shots:
        return ai.complete(provider, system, prompt, schema, model)
    with image_files(shots) as (files, shown):
        return ai.look(provider, system, shown + prompt, files, schema, model)
