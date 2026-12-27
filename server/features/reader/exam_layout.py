"""Austauschformat für belegte Klausurlayouts und extern erstellte Probeklausuren.

Fälle, Punkteschema, Rechenwege und Prüfungen folgen dem Verfahren aus Julians MockExam-Tool (eigenständig
umgesetzt). Alle Felder dafür sind optional, ältere Layouts und Entwürfe bleiben gültig.
"""

import time
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

import ai
import core
from features.reader import calc

MAX_TASKS = 40
MAX_DRAFTS = 30
FILE_NAME = "klausurlayouts.json"
ShortText = Annotated[str, Field(min_length=1, max_length=300)]
Ident = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")]
Points = Annotated[float, Field(ge=0.5, le=1000, multiple_of=0.5)]
Number = Annotated[float, Field(allow_inf_nan=False)]
Tolerance = Annotated[float, Field(ge=0, allow_inf_nan=False)]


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
    """`gemischt` erlaubt alle Aufgabentypen, `fall` zählt Fälle mit Unterfragen. Entweder gleiche Punkte je Aufgabe
    (`punkte_pro_aufgabe`) oder eine Abschnittssumme (`punkte`), dann nennt jede Aufgabe des Entwurfs ihre Punkte."""

    titel: ShortText
    format: Literal["multiple-choice", "freitext", "gemischt", "fall"]
    anzahl: int = Field(ge=1, le=MAX_TASKS)
    punkte_pro_aufgabe: int | None = Field(default=None, ge=1, le=100)
    punkte: int | None = Field(default=None, ge=1, le=4000)

    @model_validator(mode="after")
    def one_kind_of_points(self):
        if (self.punkte_pro_aufgabe is None) == (self.punkte is None):
            raise ValueError("Ein Abschnitt nennt entweder punkte_pro_aufgabe oder punkte (Summe)")
        if self.format == "fall" and self.punkte is None:
            raise ValueError("Ein Abschnitt mit Fällen nennt punkte als Summe, die Unterfragen tragen eigene Punkte")
        return self

    @property
    def total(self) -> int:
        return self.punkte if self.punkte is not None else self.anzahl * self.punkte_pro_aufgabe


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
        if sum(s.total for s in self.abschnitte) != self.punkte:
            raise ValueError("Die Summe der Abschnittspunkte muss den Gesamtpunkten entsprechen")
        if {field for source in self.belege for field in source.belegt} != {"dauer", "punkte", "abschnitte"}:
            raise ValueError("Bearbeitungszeit, Punkte und Abschnitte brauchen jeweils einen Beleg")
        if not any(source.art in ("altklausur", "mock-examen") for source in self.belege):
            raise ValueError("Mindestens eine Altklausur oder ein Mock-Examen muss als Quelle angegeben werden")
        return self


class Table(Format):
    titel: ShortText | None = None
    spalten: list[Annotated[str, Field(max_length=300)]] = Field(min_length=1, max_length=12)
    zeilen: list[list[Annotated[str, Field(max_length=300)]]] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def rectangular(self):
        if any(len(row) != len(self.spalten) for row in self.zeilen):
            raise ValueError("Jede Tabellenzeile braucht so viele Zellen wie Spalten")
        return self


class Group(Format):
    """Gemeinsamer Kontext (Fall) mehrerer Unterfragen. Feldnamen wie bei importierten Altklausuren
    (`task_pool.Group`), aber ohne PDF-Seiten, weil ein Entwurf keine Originalquelle hat."""

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    titel: ShortText | None = None
    kontext: str = Field(min_length=1, max_length=12_000)
    tabellen: list[Table] = Field(default_factory=list, max_length=6)


class Step(Format):
    schritt: ShortText
    punkte: Points


class NumberKey(Format):
    """Zahlenantwort: wird ohne KI verglichen, keine Teilpunkte."""

    wert: Number
    toleranz: Tolerance = 0.01
    einheit: Annotated[str, Field(max_length=30)] | None = None


class Calculation(Format):
    """Ein nachrechenbarer Schritt. Spätere Ausdrücke dürfen `name` verwenden, auch in weiteren Unterfragen des Falls.
    `ergebnis` markiert Werte, die eine unabhängige Zweitlösung ebenfalls erreichen muss."""

    name: Ident
    bezeichnung: ShortText
    ausdruck: ShortText
    wert: Number
    toleranz: Tolerance = 0.01
    einheit: Annotated[str, Field(max_length=30)] | None = None
    ergebnis: bool = False


class Equation(Format):
    """Kontrollgleichung, z. B. Bilanzsumme: `links` und `rechts` müssen denselben Wert ergeben."""

    bezeichnung: ShortText
    links: ShortText
    rechts: ShortText
    toleranz: Tolerance = 0.01


class AnswerField(Format):
    """Schreibraum auf dem gedruckten Bogen. Ohne Angabe wählt StudyHub nach Kursprofil und Punkten."""

    art: Literal["kariert", "liniert", "leer", "journal", "t-konten", "tabelle", "koordinaten"]
    umfang: int | None = Field(default=None, ge=1, le=60, description="Zeilen, bei t-konten und koordinaten Anzahl")
    spalten: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=8)


class Task(Format):
    abschnitt: ShortText
    frage: str = Field(min_length=1, max_length=5000)
    optionen: list[ShortText] = Field(default_factory=list, max_length=10)
    richtig: list[int] = Field(default_factory=list, max_length=10)
    loesung: str = Field(min_length=1, max_length=5000)
    gruppe_id: str | None = Field(default=None, max_length=40)
    nummer: str | None = Field(default=None, min_length=1, max_length=20)
    punkte: Points | None = None
    themen: list[Annotated[str, Field(min_length=3, max_length=80)]] = Field(default_factory=list, max_length=3)
    zahl: NumberKey | None = None
    punkteschema: list[Step] = Field(default_factory=list, max_length=20)
    rechnungen: list[Calculation] = Field(default_factory=list, max_length=40)
    pruefungen: list[Equation] = Field(default_factory=list, max_length=10)
    antwortfeld: AnswerField | None = None

    @model_validator(mode="after")
    def valid_extras(self):
        if self.optionen and self.zahl:
            raise ValueError("Eine Aufgabe hat entweder Antwortoptionen oder eine Zahlenantwort")
        if self.punkteschema and (self.optionen or self.zahl):
            raise ValueError("Ein Punkteschema gibt es nur bei Freitext")
        if len({topic.casefold() for topic in self.themen}) != len(self.themen):
            raise ValueError("Doppelte Themenzuordnung")
        return self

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
    gruppen: list[Group] = Field(default_factory=list, max_length=20)
    ersetzt: str | None = Field(default=None, max_length=40, description="ID eines Entwurfs, den dieser korrigiert")


BASE_FIELDS = {"abschnitt", "frage", "optionen", "richtig", "loesung"}


def _dump_task(task: Task) -> dict:
    """Nur belegte Zusatzfelder speichern: Einfache Aufgaben sehen aus wie vor H74."""
    return {k: v for k, v in task.model_dump(mode="json").items() if k in BASE_FIELDS or v not in (None, [])}


def _dump_layout(layout: Layout) -> dict:
    data = layout.model_dump(mode="json")
    data["abschnitte"] = [{k: v for k, v in section.items() if v is not None} for section in data["abschnitte"]]
    return data


def get(data_dir: Path, course: str) -> dict:
    return core.load_json(data_dir / FILE_NAME, {}).get(course, {"revision": 0, "layout": None})


def drafts(config: dict) -> list[dict]:
    """Alle Entwürfe eines Kurses; ein älterer einzelner Entwurf zählt als einer davon."""
    items = list(config.get("entwuerfe") or [])
    if config.get("entwurf"):
        items.insert(0, {"id": "alt", "titel": "Entwurf", "erstellt": 0, "aufgaben": config["entwurf"]})
    return items


def tasks_of(config: dict, draft: dict) -> list[dict]:
    """Aufgaben eines gespeicherten Entwurfs in Klausurreihenfolge, mit Punkten und Falltext."""
    return ordered_tasks(Layout.model_validate(config["layout"]), [Task.model_validate(t) for t in draft["aufgaben"]],
                         [Group.model_validate(g) for g in draft.get("gruppen", [])])


def fits(config: dict, draft: dict) -> bool:
    try:
        tasks_of(config, draft)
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


def _check_status(check: dict | None) -> dict | None:
    """Prüfstand für die Oberfläche. Nennt nur Aufgabennummern, nie Lösungen."""
    if not check:
        return None
    return {"stand": check["stand"], "zeit": check["zeit"],
            "aufgaben": sorted({p["aufgabe"] for p in check["punkte"] if p["art"] not in ("unklar", "ungeprueft")}),
            **{art: sorted({p["aufgabe"] for p in check["punkte"] if p["art"] == art})
               for art in ("unklar", "ungeprueft")}}


def public(data_dir: Path, course: str) -> dict:
    config = get(data_dir, course)
    items = [{"id": item["id"], "titel": item["titel"], "aufgaben": len(item["aufgaben"]),
              "passt": bool(config.get("layout")) and fits(config, item),
              "pruefung": _check_status(item.get("pruefung"))} for item in drafts(config)]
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
        layout = _dump_layout(update.layout)
        if before["layout"] != layout:
            # Entwürfe bleiben erhalten; „passt“ wird beim Lesen gegen das neue Layout geprüft.
            courses[course] = {"revision": before["revision"] + 1, "layout": layout,
                               "entwuerfe": drafts(before)}
            core.save_json(file, courses)
    return public(data_dir, course)


def ordered_tasks(layout: Layout, tasks: list[Task], groups: list[Group] | None = None) -> list[dict]:
    sections = {section.titel: section for section in layout.abschnitte}
    known = {group.id: group.model_dump(mode="json", exclude_none=True) for group in groups or []}
    if len(known) != len(groups or []):
        raise ai.AIError("Gruppen-IDs müssen eindeutig sein")
    grouped: dict[str, list[Task]] = {title: [] for title in sections}
    owner: dict[str, str] = {}
    for task in tasks:
        if task.abschnitt not in sections:
            raise ai.AIError(f"Unbekannter Klausurabschnitt: {task.abschnitt}")
        form = sections[task.abschnitt].format
        if ((form == "multiple-choice" and not task.optionen) or (form == "freitext" and task.optionen)
                or (form == "fall") != bool(task.gruppe_id)):
            raise ai.AIError(f"Falsches Aufgabenformat im Abschnitt {task.abschnitt}")
        if task.gruppe_id:
            if task.gruppe_id not in known:
                raise ai.AIError(f"Unbekannter Fall: {task.gruppe_id}")
            if owner.setdefault(task.gruppe_id, task.abschnitt) != task.abschnitt:
                raise ai.AIError(f"Fall {task.gruppe_id} steht in mehreren Abschnitten")
        grouped[task.abschnitt].append(task)
    if unused := known.keys() - owner.keys():
        raise ai.AIError(f"Fall ohne Unterfragen: {', '.join(sorted(unused))}")
    ordered = []
    for title, section in sections.items():
        items = grouped[title]
        if section.format == "fall":
            order = list(dict.fromkeys(task.gruppe_id for task in items))
            if len(order) != section.anzahl:
                raise ai.AIError(f"Abschnitt {title} braucht genau {section.anzahl} Fälle")
            items = sorted(items, key=lambda task: order.index(task.gruppe_id))
        elif len(items) != section.anzahl:
            raise ai.AIError(f"Abschnitt {title} braucht genau {section.anzahl} Aufgaben")
        points = [_points(section, task) for task in items]
        if sum(points) != section.total:
            raise ai.AIError(f"Die Aufgabenpunkte im Abschnitt {title} ergeben {sum(points):g} statt {section.total}")
        for task, value in zip(items, points, strict=True):
            data = {**_dump_task(task), "punkte": int(value) if value == int(value) else value}
            if task.gruppe_id:
                del data["gruppe_id"]
                data["gruppe"] = known[task.gruppe_id]
            ordered.append(data)
    return ordered


def _points(section: Section, task: Task) -> float:
    value = task.punkte if task.punkte is not None else section.punkte_pro_aufgabe
    if value is None:
        raise ai.AIError(f"Im Abschnitt {section.titel} braucht jede Aufgabe eigene Punkte")
    if section.punkte_pro_aufgabe is not None and value != section.punkte_pro_aufgabe:
        raise ai.AIError(f"Im Abschnitt {section.titel} hat jede Aufgabe {section.punkte_pro_aufgabe} Punkte")
    if task.punkteschema and sum(step.punkte for step in task.punkteschema) != value:
        raise ai.AIError(f"Das Punkteschema ergibt nicht {value:g} Punkte: {label(task)}")
    return value


def label(task: Task) -> str:
    return f"Aufgabe {task.nummer}" if task.nummer else f"„{task.frage[:60]}“"


def arithmetic_errors(tasks: list[Task]) -> list[str]:
    """Rechnet alle Musterlösungen nach. Unterfragen eines Falls teilen sich ihre Namen."""
    spaces: dict[str, dict[str, float]] = {}
    errors = []
    for i, task in enumerate(tasks):
        names = spaces.setdefault(task.gruppe_id or f"#{i}", {})
        for step in task.rechnungen:
            where = f"{label(task)}, {step.bezeichnung}"
            if step.name in names:
                errors.append(f"{where}: Name {step.name} doppelt vergeben")
                continue
            try:
                value = calc.value(step.ausdruck, names)
            except calc.CalcError as error:
                errors.append(f"{where}: {error}")
                value = step.wert
            if not _close(value, step.wert, step.toleranz):
                errors.append(f"{where}: {step.ausdruck} ergibt {value:.6g}, angegeben sind {step.wert:.6g}")
            names[step.name] = value
        for equation in task.pruefungen:
            where = f"{label(task)}, {equation.bezeichnung}"
            try:
                left, right = calc.value(equation.links, names), calc.value(equation.rechts, names)
            except calc.CalcError as error:
                errors.append(f"{where}: {error}")
                continue
            if not _close(left, right, equation.toleranz):
                errors.append(f"{where}: {left:.6g} ist ungleich {right:.6g}")
        results = [step for step in task.rechnungen if step.ergebnis]
        if task.zahl and results and not any(_close(step.wert, task.zahl.wert, task.zahl.toleranz) for step in results):
            errors.append(f"{label(task)}: Die Zahlenantwort passt zu keinem Ergebnis der Rechnung")
    return errors


def _close(a: float, b: float, tolerance: float) -> bool:
    return abs(a - b) <= tolerance + 1e-9 * max(1.0, abs(a), abs(b))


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
        ordered_tasks(Layout.model_validate(entry["layout"]), draft.aufgaben, draft.gruppen)
        if errors := arithmetic_errors(draft.aufgaben):
            more = f" (und {len(errors) - 5} weitere)" if len(errors) > 5 else ""
            raise ai.AIError("Die Musterlösung geht rechnerisch nicht auf. " + "; ".join(errors[:5]) + more)
        content = {"aufgaben": [_dump_task(task) for task in draft.aufgaben]}
        if draft.gruppen:
            content["gruppen"] = [group.model_dump(mode="json", exclude_none=True) for group in draft.gruppen]
        items = drafts(entry)
        same = next((item for item in items if item["aufgaben"] == content["aufgaben"]
                     and item.get("gruppen") == content.get("gruppen")), None)
        if draft.ersetzt:
            old = next((item for item in items if item["id"] == draft.ersetzt), None)
            if not old:
                raise ai.AIError("Der zu ersetzende Entwurf existiert nicht mehr")
            if old is not same:  # geänderter Inhalt: gleiche Kachel und Ergebnisse, aber wieder ungeprüft
                for key in ("gruppen", "pruefung"):
                    old.pop(key, None)
                old.update(content)
            old["titel"] = draft.titel or old["titel"]
        elif same:
            same["titel"] = draft.titel or same["titel"]
        else:
            items.append({"id": uuid4().hex[:12], "titel": draft.titel or f"Probeklausur {len(items) + 1}",
                          "erstellt": time.time(), **content})
        entry.pop("entwurf", None)
        entry["entwuerfe"] = items[-MAX_DRAFTS:]
        core.save_json(file, courses)
    return public(data_dir, course)


def save_check(data_dir: Path, course: str, draft: dict, check: dict) -> None:
    """Ergebnis der Zweitlösung am Entwurf ablegen, sofern er sich währenddessen nicht geändert hat."""
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        entry = courses.get(course) or {}
        items = drafts(entry)
        target = next((item for item in items if item["id"] == draft["id"]), None)
        if not target or any(target.get(key) != draft.get(key) for key in ("aufgaben", "gruppen")):
            raise ai.AIError("Der Entwurf wurde während der Prüfung geändert. Bitte erneut prüfen.")
        target["pruefung"] = check
        entry.pop("entwurf", None)
        entry["entwuerfe"] = items
        core.save_json(file, courses)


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
