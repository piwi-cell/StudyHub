"""Austauschformat für belegte Klausurlayouts und extern erstellte Probeklausuren."""

import time
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

import ai
import core

MAX_TASKS = 40
MAX_DRAFTS = 30
FILE_NAME = "klausurlayouts.json"
ShortText = Annotated[str, Field(min_length=1, max_length=300)]


class Format(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Evidence(Format):
    art: Literal["altklausur", "mock-examen", "lernstrategie", "vorgabe"]
    belegt: list[Literal["dauer", "punkte", "abschnitte"]] = Field(min_length=1, max_length=3)
    pfad: str | None = Field(default=None, max_length=1000)
    externe_datei: ShortText | None = None
    seite: int | None = Field(default=None, ge=1)
    nachweis: ShortText

    @model_validator(mode="after")
    def evidence_has_source(self):
        if self.pfad and self.externe_datei:
            raise ValueError("Ein Beleg nennt entweder einen Kurspfad oder eine im KI-Client gelesene Datei")
        if self.art != "vorgabe" and not (self.pfad or self.externe_datei):
            raise ValueError("Dokumentbelege brauchen einen Kurspfad oder eine im KI-Client gelesene Datei")
        return self


class Section(Format):
    titel: ShortText
    format: Literal["multiple-choice", "freitext"]
    anzahl: int = Field(ge=1, le=MAX_TASKS)
    punkte_pro_aufgabe: int = Field(ge=1, le=100)


class Layout(Format):
    schema_version: Literal[1] = 1
    minuten: int = Field(ge=1, le=360)
    punkte: int = Field(ge=1, le=4000)
    abschnitte: list[Section] = Field(min_length=1, max_length=20)
    belege: list[Evidence] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def consistent(self):
        if len({s.titel for s in self.abschnitte}) != len(self.abschnitte):
            raise ValueError("Abschnittstitel müssen eindeutig sein")
        if sum(s.anzahl for s in self.abschnitte) > MAX_TASKS:
            raise ValueError(f"Maximal {MAX_TASKS} Aufgaben pro Klausur")
        if sum(s.anzahl * s.punkte_pro_aufgabe for s in self.abschnitte) != self.punkte:
            raise ValueError("Die Summe der Abschnittspunkte muss den Gesamtpunkten entsprechen")
        if {field for source in self.belege for field in source.belegt} != {"dauer", "punkte", "abschnitte"}:
            raise ValueError("Bearbeitungszeit, Punkte und Abschnitte brauchen jeweils einen Beleg")
        if not any(source.art in ("altklausur", "mock-examen") for source in self.belege):
            raise ValueError("Mindestens eine Altklausur oder ein Mock-Examen muss als Quelle angegeben werden")
        return self


class Task(Format):
    abschnitt: ShortText
    frage: str = Field(min_length=1, max_length=5000)
    optionen: list[ShortText] = Field(default_factory=list, max_length=10)
    richtig: list[int] = Field(default_factory=list, max_length=10)
    loesung: str = Field(min_length=1, max_length=3000)

    @model_validator(mode="after")
    def valid_choices(self):
        if self.optionen:
            if len(set(self.optionen)) < 2 or len(set(self.optionen)) != len(self.optionen):
                raise ValueError("Multiple Choice braucht mindestens zwei unterschiedliche Optionen")
            if not self.richtig or len(set(self.richtig)) != len(self.richtig) or any(
                n < 0 or n >= len(self.optionen) for n in self.richtig
            ):
                raise ValueError("Richtige Antwortoptionen müssen als gültige Indizes ab 0 angegeben werden")
        elif self.richtig:
            raise ValueError("Antwortindizes sind nur bei Multiple Choice möglich")
        return self


class LayoutUpdate(Format):
    revision: int = Field(ge=0)
    layout: Layout


class Draft(Format):
    revision: int = Field(ge=1)
    titel: str | None = Field(default=None, min_length=1, max_length=80)
    aufgaben: list[Task] = Field(min_length=1, max_length=MAX_TASKS)


def get(data_dir: Path, course: str) -> dict:
    return core.load_json(data_dir / FILE_NAME, {}).get(course, {"revision": 0, "layout": None})


def drafts(config: dict) -> list[dict]:
    """Alle Entwürfe eines Kurses; ein älterer einzelner Entwurf zählt als einer davon."""
    items = list(config.get("entwuerfe") or [])
    if config.get("entwurf"):
        items.insert(0, {"id": "alt", "titel": "Entwurf", "erstellt": 0, "aufgaben": config["entwurf"]})
    return items


def fits(config: dict, draft: dict) -> bool:
    try:
        ordered_tasks(Layout.model_validate(config["layout"]), [Task.model_validate(t) for t in draft["aufgaben"]])
    except (ai.AIError, ValueError, TypeError):
        return False
    return True


def pick(config: dict, draft_id: str | None) -> dict:
    """Gewählter Entwurf, sonst der neueste passende."""
    items = drafts(config)
    if draft_id is not None:
        items = [item for item in items if item["id"] == draft_id]
        if not items:
            raise ai.AIError("Dieser Entwurf existiert nicht mehr")
    for item in reversed(items):
        if config.get("layout") and fits(config, item):
            return item
    raise ai.AIError("Es fehlt ein Entwurf, der zum aktuellen Layout passt")


def public(data_dir: Path, course: str) -> dict:
    config = get(data_dir, course)
    items = [{"id": item["id"], "titel": item["titel"], "aufgaben": len(item["aufgaben"]),
              "passt": bool(config.get("layout")) and fits(config, item)} for item in drafts(config)]
    return {"revision": config["revision"], "layout": config["layout"],
            "entwurf": any(item["passt"] for item in items), "entwuerfe": items}


def save(data_dir: Path, course: str, update: LayoutUpdate, files: list[Path]) -> dict:
    available = {core.nfc(path.relative_to(core.MIRROR_DIR).as_posix()) for path in files}
    for evidence in update.layout.belege:
        if evidence.pfad:
            path = core.nfc(evidence.pfad)
            if not path.startswith(course + "/") or path not in available:
                raise ai.AIError(f"Belegdatei fehlt im Kurs: {path}")
            evidence.pfad = path
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        before = courses.get(course, {"revision": 0, "layout": None})
        if before["revision"] != update.revision:
            raise ai.AIError("Das Klausurlayout wurde inzwischen geändert. Lade die aktuelle Revision neu.")
        layout = update.layout.model_dump(mode="json")
        if before["layout"] != layout:
            # Entwürfe bleiben erhalten; „passt“ wird beim Lesen gegen das neue Layout geprüft.
            courses[course] = {"revision": before["revision"] + 1, "layout": layout,
                               "entwuerfe": drafts(before)}
            core.save_json(file, courses)
    return public(data_dir, course)


def ordered_tasks(layout: Layout, tasks: list[Task]) -> list[dict]:
    sections = {section.titel: section for section in layout.abschnitte}
    grouped: dict[str, list[Task]] = {title: [] for title in sections}
    for task in tasks:
        if task.abschnitt not in sections:
            raise ai.AIError(f"Unbekannter Klausurabschnitt: {task.abschnitt}")
        if bool(task.optionen) != (sections[task.abschnitt].format == "multiple-choice"):
            raise ai.AIError(f"Falsches Aufgabenformat im Abschnitt {task.abschnitt}")
        grouped[task.abschnitt].append(task)
    ordered = []
    for title, section in sections.items():
        if len(grouped[title]) != section.anzahl:
            raise ai.AIError(f"Abschnitt {title} braucht genau {section.anzahl} Aufgaben")
        ordered.extend({**task.model_dump(mode="json"), "punkte": section.punkte_pro_aufgabe}
                       for task in grouped[title])
    return ordered


def save_draft(data_dir: Path, course: str, draft: Draft) -> dict:
    for task in draft.aufgaben:
        options = {" ".join(o.split()).casefold() for o in task.optionen}
        if len(options) != len(task.optionen):
            raise ai.AIError("Antwortoptionen unterscheiden sich nur in Schreibweise oder Leerzeichen")
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        entry = courses.get(course)
        if not entry or entry["revision"] != draft.revision:
            raise ai.AIError("Lade zuerst das aktuelle Klausurlayout und verwende seine Revision")
        ordered_tasks(Layout.model_validate(entry["layout"]), draft.aufgaben)
        tasks = [task.model_dump(mode="json") for task in draft.aufgaben]
        items = drafts(entry)
        same = next((item for item in items if item["aufgaben"] == tasks), None)
        if same:
            same["titel"] = draft.titel or same["titel"]
        else:
            items.append({"id": uuid4().hex[:12], "titel": draft.titel or f"Probeklausur {len(items) + 1}",
                          "erstellt": time.time(), "aufgaben": tasks})
        entry.pop("entwurf", None)
        entry["entwuerfe"] = items[-MAX_DRAFTS:]
        core.save_json(file, courses)
    return public(data_dir, course)


def edit_draft(data_dir: Path, course: str, draft_id: str, *, title: str | None = None, delete: bool = False) -> dict:
    """Benennt einen Entwurf um oder entfernt ihn. Ein laufender Versuch behält seine Aufgaben."""
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        entry = courses.get(course)
        items = drafts(entry) if entry else []
        target = next((item for item in items if item["id"] == draft_id), None)
        if not target:
            raise ai.AIError("Dieser Entwurf existiert nicht mehr")
        if delete:
            items.remove(target)
        elif title:
            target["titel"] = title
        entry.pop("entwurf", None)
        entry["entwuerfe"] = items
        core.save_json(file, courses)
    return public(data_dir, course)


def rename_course(data_dir: Path, old: str, new: str) -> None:
    file = data_dir / FILE_NAME
    if not file.exists():
        return
    with core.locked(file):
        courses = core.load_json(file, {})
        if old in courses:
            entry = courses.pop(old)
            for evidence in entry["layout"]["belege"]:
                if evidence["pfad"]:
                    evidence["pfad"] = core.moved_path(evidence["pfad"], old, new) or evidence["pfad"]
            courses[new] = entry
            core.save_json(file, courses)
