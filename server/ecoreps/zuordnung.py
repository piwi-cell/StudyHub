"""Zuordnung Vorlesung ↔ ecoreps-Kapitel („dazu passt ecoreps-Kapitel 04“).

Ablage: <Datenordner>/ecoreps/<kürzel>/zuordnung.json = {Inhaltshash: {"kapitel": id, "pfad": letzter Pfad,
"von": "manuell" | "ki"}}. Der Schlüssel ist der Inhaltshash der Datei (wie beim KI-Cache): Umbenennen oder
Verschieben bricht die Zuordnung nicht, eine neue Fassung der Datei hat sie nicht mehr (sie passt dann ggf. nicht
mehr). Ein KI-Vorschlag wird nie von selbst gespeichert, nur nach einem Klick.
"""

from pathlib import Path

import ai
import core
from ecoreps import parse, store

SYSTEM = (
    "Du ordnest eine Vorlesungsdatei einem Kapitel eines Online-Kurses zu. Antworte nur mit Kapiteln aus der "
    "Liste (id exakt übernehmen), das passendste zuerst. Nenne höchstens drei und lass Kapitel weg, die nicht "
    "klar zum Inhalt der Datei passen. Ist keines passend, liefere eine leere Liste."
)
EXCERPT = 6000  # Zeichen aus den ersten Seiten der Datei
MAX_SUGGESTIONS = 3


def _file(slug: str) -> Path:
    return store.tech_dir() / store._slug(slug) / "zuordnung.json"


def chapters(slug: str) -> list[dict]:
    """Kapitel mit Inhalt in Lesereihenfolge: [{id, nr, titel, bereich}]."""
    skeleton = store.load_raw(store.course_file(slug))
    if not skeleton:
        raise store.StoreError("Kurs noch nicht abgeglichen")
    course = parse.parse_course(skeleton)
    return [{"id": chapter.id, "nr": chapter.nr, "titel": chapter.title, "bereich": column.title}
            for column, chapter in course.walk() if chapter.has_content]


def load(slug: str) -> dict[str, dict]:
    return store.load_raw(_file(slug)) or {}


def assign(slug: str, file_hash: str, chapter_id: str | None, path: str = "", by: str = "manuell") -> None:
    """Datei einem Kapitel zuordnen oder (chapter_id None) die Zuordnung lösen."""
    if chapter_id is not None and chapter_id not in {c["id"] for c in chapters(slug)}:
        raise store.StoreError("Dieses Kapitel gibt es im Kurs nicht")
    if by not in ("manuell", "ki"):
        raise store.StoreError("Unbekannte Herkunft der Zuordnung")
    target = _file(slug)
    with core.locked(target):
        data = load(slug)
        if chapter_id is None:
            data.pop(file_hash, None)
        else:
            data[file_hash] = {"kapitel": chapter_id, "pfad": core.nfc(path), "von": by}
        core.save_json(target, data)


def for_files(slug: str, hashes: dict[str, str]) -> dict[str, dict]:
    """Zuordnungen für Dateien eines Kurses: {Pfad: {id, nr, titel, von}}; hashes: Pfad -> Inhaltshash."""
    data = load(slug)
    if not data:
        return {}
    by_id = {c["id"]: c for c in chapters(slug)}
    result = {}
    for path, digest in hashes.items():
        entry = data.get(digest)
        chapter = by_id.get(entry["kapitel"]) if entry else None
        if chapter:
            result[path] = {"id": chapter["id"], "nr": chapter["nr"], "titel": chapter["titel"], "von": entry["von"]}
    return result


def _schema(ids: list[str]) -> dict:
    item = {"type": "object", "additionalProperties": False,
            "properties": {"id": {"type": "string", "enum": ids}, "grund": {"type": "string"}},
            "required": ["id", "grund"]}
    return {"type": "object", "additionalProperties": False,
            "properties": {"vorschlaege": {"type": "array", "items": item}}, "required": ["vorschlaege"]}


def _excerpt(path: Path) -> str:
    try:
        pages = ai.extract_pages(path)
    except (ai.AIError, OSError):
        return ""
    return "\n".join(pages[:6]).strip()[:EXCERPT]


def suggest(slug: str, path: Path, provider: str, model: str | None = None) -> list[dict]:
    """Bis zu drei passende Kapitel für eine Datei: [{id, nr, titel, bereich, grund}]. Speichert nichts."""
    available = chapters(slug)
    if not available:
        raise store.StoreError("Der Kurs hat noch keine Kapitel")
    text = _excerpt(path)
    if not text:
        raise store.StoreError("Aus der Datei ließ sich kein Text lesen (Scan?): bitte von Hand zuordnen")
    listing = "\n".join(f'<kapitel id="{c["id"]}">{c["nr"]} {c["titel"]} ({c["bereich"]})</kapitel>'
                        for c in available)
    prompt = f"<kapitel_liste>\n{listing}\n</kapitel_liste>\n\n<datei name=\"{path.name}\">\n{text}\n</datei>"
    output = ai.complete(provider, SYSTEM, prompt, _schema([c["id"] for c in available]), model)
    by_id = {c["id"]: c for c in available}
    found, seen = [], set()
    for item in output.get("vorschlaege", []):
        chapter = by_id.get(item.get("id")) if isinstance(item, dict) else None
        if chapter and chapter["id"] not in seen:
            seen.add(chapter["id"])
            found.append({**chapter, "grund": str(item.get("grund", ""))[:200]})
    return found[:MAX_SUGGESTIONS]
