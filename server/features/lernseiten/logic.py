"""Lernseiten: frei gestaltete Lerninhalte je Kurs aus Blöcken (Fachlogik des Bausteins „Lernseiten“).

Eine Lernseite hat einen Titel und eine Liste von Blöcken. Jeder Block hat dieselben Felder; was sie bedeuten,
sagt typ (siehe BLOCK_TYPES). So passt dasselbe Format zu MCP (Claude Desktop legt Seiten an), zur
KI-Erstellung in der App (striktes JSON-Schema für alle Anbieter) und zur Oberfläche.
Aufgaben bekommen einen Lernstand („gekonnt“ oder „nochmal“), der beim Überarbeiten einer Seite erhalten
bleibt, solange der Aufgabentitel gleich bleibt.

Daten: <data_dir>/seiten.json = {Kursordner: [Seite, …]}. Vor dem Baustein gab es feste „Kurs-Skills“
(Formelsammlung, Mindmap, Glossar, Übungsaufgaben) in APP_DIR/KI/kurs-skills.json; from_legacy_skill() macht
daraus Seiten.
"""

import hashlib
import html
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import core

STORE_NAME = "seiten.json"
LEGACY_SKILLS = Path("KI") / "kurs-skills.json"  # relativ zu APP_DIR
MAX_PAGES = 60  # je Kurs
MAX_BLOCKS = 300  # je Seite
STAENDE = ("gekonnt", "nochmal")

# typ → was die Felder bedeuten (für MCP-Beschreibung, KI-Anweisung und Einweisung)
BLOCK_TYPES = {
    "abschnitt": "Zwischenüberschrift: titel",
    "text": "Fließtext: titel (optional), text in einfachem Markdown (Absätze, - Stichpunkte, **fett**, ## Titel)",
    "formel": "Formel: titel = Name, formel = nur die Formel (z. B. „K_n = K_0 · q^n“), text = Symbole und wann man "
              "sie benutzt",
    "begriff": "Fachbegriff: titel = Begriff, text = Erklärung in 1–2 Sätzen",
    "aufgabe": "Übungsaufgabe: titel, text = Aufgabenstellung, loesung = vollständiger Lösungsweg, schwierigkeit "
               "(leicht, mittel, schwer); in StudyHub aufklappbar und als „gekonnt“/„nochmal“ markierbar",
    "mindmap": "Ast einer Mindmap: titel = Hauptthema, punkte = Unterpunkte (Stichworte); aufeinanderfolgende "
               "mindmap-Blöcke ergeben eine Mindmap mit dem Seitentitel in der Mitte",
    "liste": "Liste: titel, punkte = Einträge (z. B. Checkliste, Schritte eines Verfahrens, typische Fehler)",
}
BlockType = Literal["abschnitt", "text", "formel", "begriff", "aufgabe", "mindmap", "liste"]


class PageError(Exception):
    """Ungültige Seite oder unbekannte Seite/Aufgabe."""


LIMITS = {"titel": 300, "text": 20_000, "formel": 500, "loesung": 20_000, "quelle": 300}  # Zeichen je Feld


class Block(BaseModel):
    model_config = ConfigDict(extra="forbid")
    typ: BlockType
    titel: str = Field("", max_length=LIMITS["titel"])
    text: str = Field("", max_length=LIMITS["text"])
    formel: str = Field("", max_length=LIMITS["formel"])
    loesung: str = Field("", max_length=LIMITS["loesung"])
    schwierigkeit: Literal["", "leicht", "mittel", "schwer"] = ""
    punkte: list[str] = Field(default_factory=list, max_length=40)
    quelle: str = Field("", max_length=LIMITS["quelle"])  # Anker wie [VL03 · F12] oder „Dateiname, S. n“


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titel: str = Field(min_length=1, max_length=120)
    beschreibung: str = Field("", max_length=500)
    bloecke: list[Block] = Field(min_length=1, max_length=MAX_BLOCKS)


def _string() -> dict:
    return {"type": "string"}


# Striktes Schema für ai.complete (alle Felder Pflicht, keine Zusatzfelder; leere Strings statt optional)
_BLOCK_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "typ": {"type": "string", "enum": list(BLOCK_TYPES)},
        "titel": _string(), "text": _string(), "formel": _string(), "loesung": _string(),
        "schwierigkeit": {"type": "string", "enum": ["", "leicht", "mittel", "schwer"]},
        "punkte": {"type": "array", "items": _string()}, "quelle": _string(),
    },
    "required": ["typ", "titel", "text", "formel", "loesung", "schwierigkeit", "punkte", "quelle"],
}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"titel": _string(), "beschreibung": _string(), "bloecke": {"type": "array", "items": _BLOCK_SCHEMA}},
    "required": ["titel", "beschreibung", "bloecke"],
}


def block_guide() -> str:
    """Erklärung der Blocktypen in einer Zeile je Typ (MCP, KI-Anweisung)."""
    return "\n".join(f"- {name}: {text}" for name, text in BLOCK_TYPES.items())


# --- Speicher ---------------------------------------------------------------------


def load(data_dir: Path) -> dict[str, list[dict]]:
    return core.load_json(data_dir / STORE_NAME, {})


def _save(data_dir: Path, data: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    core.save_json(data_dir / STORE_NAME, {k: v for k, v in data.items() if v})


def pages(data_dir: Path, course: str) -> list[dict]:
    return load(data_dir).get(core.nfc(course), [])


def _slug(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", core.nfc(title).lower().translate(str.maketrans("äöüß", "aous"))).strip("-")
    return slug[:40] or "seite"


def _block_id(block: dict, index: int) -> str:
    """Stabile ID: Aufgaben nach Titel (Lernstand bleibt beim Überarbeiten), sonst nach Position."""
    key = f"aufgabe:{block['titel']}" if block["typ"] == "aufgabe" and block["titel"] else f"{block['typ']}:{index}"
    return "b" + hashlib.sha1(key.encode()).hexdigest()[:10]


def save_page(data_dir: Path, course: str, page: dict | Page, source: str, page_id: str | None = None,
              overwrite: bool = False) -> dict:
    """Legt eine Seite an oder ersetzt sie (page_id bzw. gleicher Titel nur mit overwrite). Liefert die Seite."""
    try:
        parsed = page if isinstance(page, Page) else Page.model_validate(page)
    except ValidationError as error:
        raise PageError(f"Seite ungültig: {error.errors()[0]['loc']} {error.errors()[0]['msg']}") from None
    data, course = load(data_dir), core.nfc(course)
    existing = data.setdefault(course, [])
    title = parsed.titel.strip()
    if page_id:
        old = next((p for p in existing if p["id"] == page_id), None)
        if not old:
            raise PageError(f"Keine Lernseite {page_id} in {course}")
    else:
        old = next((p for p in existing if p["titel"].casefold() == title.casefold()), None)
        if old and not overwrite:
            raise PageError(f"In {course} gibt es schon die Lernseite „{old['titel']}“ (id {old['id']}). Zum "
                            "Ersetzen overwrite=true setzen oder einen anderen Titel wählen.")
    if not old and len(existing) >= MAX_PAGES:
        raise PageError(f"Höchstens {MAX_PAGES} Lernseiten je Kurs")
    states = {b["id"]: b.get("stand") for b in old["bloecke"]} if old else {}
    blocks = []
    for index, block in enumerate(parsed.bloecke):
        entry = {k: v.strip() if isinstance(v, str) else [p.strip() for p in v if p.strip()]
                 for k, v in block.model_dump().items()}
        entry = {k: v for k, v in entry.items() if v or k == "typ"}
        entry.setdefault("titel", "")
        entry["id"] = _block_id(entry, index)
        if states.get(entry["id"]):
            entry["stand"] = states[entry["id"]]
        blocks.append(entry)
    now = time.time()
    if old:
        new_id = old["id"]
    else:
        base, n, taken = _slug(title), 2, {p["id"] for p in existing}
        new_id = base
        while new_id in taken:
            new_id, n = f"{base}-{n}", n + 1
    result = {"id": new_id, "titel": title, "beschreibung": parsed.beschreibung.strip(), "bloecke": blocks,
              "quelle": source, "erstellt": old["erstellt"] if old else now, "geaendert": now}
    if old:
        existing[existing.index(old)] = result
    else:
        existing.append(result)
    _save(data_dir, data)
    return result


def _find(data: dict, course: str, page_id: str) -> dict:
    page = next((p for p in data.get(core.nfc(course), []) if p["id"] == page_id), None)
    if not page:
        raise PageError("Lernseite nicht gefunden")
    return page


def delete_page(data_dir: Path, course: str, page_id: str) -> dict:
    data = load(data_dir)
    page = _find(data, course, page_id)
    data[core.nfc(course)].remove(page)
    _save(data_dir, data)
    return page


def rename_page(data_dir: Path, course: str, page_id: str, title: str) -> dict:
    title = title.strip()
    if not title or len(title) > 120:
        raise PageError("Titel: 1 bis 120 Zeichen")
    data = load(data_dir)
    page = _find(data, course, page_id)
    page["titel"], page["geaendert"] = title, time.time()
    _save(data_dir, data)
    return page


def set_state(data_dir: Path, course: str, page_id: str, block_id: str, state: str | None) -> dict:
    """Lernstand einer Aufgabe: „gekonnt“, „nochmal“ oder None (zurücksetzen)."""
    if state is not None and state not in STAENDE:
        raise PageError(f"Unbekannter Stand {state}")
    data = load(data_dir)
    page = _find(data, course, page_id)
    block = next((b for b in page["bloecke"] if b["id"] == block_id and b["typ"] == "aufgabe"), None)
    if not block:
        raise PageError("Aufgabe nicht gefunden")
    if state:
        block["stand"] = state
    else:
        block.pop("stand", None)
    _save(data_dir, data)
    return block


def open_tasks(page: dict) -> int:
    """Aufgaben, die noch nicht „gekonnt“ sind."""
    return sum(1 for b in page["bloecke"] if b["typ"] == "aufgabe" and b.get("stand") != "gekonnt")


def summary(page: dict) -> dict:
    """Kurzform für MCP list_learning_pages."""
    counts: dict[str, int] = {}
    for block in page["bloecke"]:
        counts[block["typ"]] = counts.get(block["typ"], 0) + 1
    return {"id": page["id"], "titel": page["titel"], "beschreibung": page.get("beschreibung", ""),
            "bloecke": counts, "aufgaben_offen": open_tasks(page), "quelle": page.get("quelle", ""),
            "geaendert": page.get("geaendert")}


def escaped(value):
    """Alle Texte HTML-maskiert (die Oberfläche setzt sie direkt ins HTML)."""
    if isinstance(value, str):
        return html.escape(value)
    if isinstance(value, list):
        return [escaped(v) for v in value]
    if isinstance(value, dict):
        return {k: escaped(v) for k, v in value.items()}
    return value


def rename_folder(data_dir: Path, old: str, new: str) -> None:
    data = load(data_dir)
    if core.nfc(old) in data:
        data.setdefault(core.nfc(new), []).extend(data.pop(core.nfc(old)))
        _save(data_dir, data)


# --- Übernahme der früheren Kurs-Skills -----------------------------------------------

LEGACY_TITLES = {"formelsammlung": "Formelsammlung", "mindmap": "Mindmap", "glossar": "Glossar",
                 "uebungsaufgaben": "Übungsaufgaben"}


def from_legacy_skill(skill: str, output: dict) -> dict | None:
    """Ergebnis eines früheren Kurs-Skills als Seite (None, wenn leer oder unbekannt)."""
    blocks: list[dict] = []
    if skill == "formelsammlung":
        for group in output.get("gruppen", []):
            blocks.append({"typ": "abschnitt", "titel": group.get("thema", "")})
            blocks += [{"typ": "formel", "titel": f.get("name", ""), "formel": f.get("formel", ""),
                        "text": f.get("erklaerung", ""), "quelle": f.get("quelle", "")}
                       for f in group.get("formeln", [])]
    elif skill == "mindmap":
        blocks = [{"typ": "mindmap", "titel": a.get("titel", ""), "punkte": a.get("unterpunkte", [])[:40],
                   "quelle": a.get("quelle", "")} for a in output.get("aeste", [])]
    elif skill == "glossar":
        blocks = [{"typ": "begriff", "titel": g.get("begriff", ""), "text": g.get("erklaerung", ""),
                   "quelle": g.get("quelle", "")} for g in output.get("begriffe", [])]
    elif skill == "uebungsaufgaben":
        blocks = [{"typ": "aufgabe", "titel": a.get("titel", ""), "text": a.get("aufgabe", ""),
                   "loesung": a.get("loesung", ""), "schwierigkeit": a.get("schwierigkeit", ""),
                   "quelle": a.get("quelle", "")} for a in output.get("aufgaben", [])]
    blocks = [{k: v[:LIMITS[k]] if k in LIMITS and isinstance(v, str) else v for k, v in b.items()} for b in blocks]
    if not blocks or skill not in LEGACY_TITLES:
        return None
    return {"titel": LEGACY_TITLES[skill], "beschreibung": "", "bloecke": blocks[:MAX_BLOCKS]}


def adopt_legacy_skills(data_dir: Path, legacy_file: Path) -> int:
    """Macht aus APP_DIR/KI/kurs-skills.json Lernseiten (Datei bleibt liegen). Liefert die Zahl der Seiten."""
    count = 0
    for course, skills in core.load_json(legacy_file, {}).items():
        for skill, result in skills.items():
            page = from_legacy_skill(skill, (result or {}).get("output") or {})
            if not page:
                continue
            try:
                save_page(data_dir, course, page, "übernommen", overwrite=False)
                count += 1
            except PageError:
                continue  # schon übernommen oder ungültig
    return count
