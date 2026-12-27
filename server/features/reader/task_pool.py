"""Aufgabenpool V1. IDs und Revisionen liegen zusammen mit der jeweiligen Originalklausur."""

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, PositiveInt, model_validator

import ai
import core
from features.reader.exam_layout import Format, ShortText

Pages = Annotated[list[PositiveInt], Field(min_length=1, max_length=100)]
Text = Annotated[str, Field(min_length=1, max_length=5000)]


class Topic(Format):
    thema_id: ShortText
    von: Literal["ki", "manuell", "quelle"]
    status: Literal["vorschlag", "bestaetigt"] = "vorschlag"


class Group(Format):
    id: ShortText
    kontext: Text
    seiten: Pages
    punkte: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class Crop(Format):
    """Vertikaler Ausschnitt in PDF-Punkten ab unterem Seitenrand."""

    unten: float = Field(ge=0, allow_inf_nan=False)
    oben: float = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def bounds(self):
        if self.unten >= self.oben:
            raise ValueError("Leerer PDF-Ausschnitt")
        return self


class Source(Format):
    ausschnitt: Crop | None = None
    art: Literal["original", "bearbeitet", "entwurf", "kandidat"]
    pfad: Text | None = None
    seiten: Pages | None = None
    layout_revision: PositiveInt | None = None


class Key(Format):
    richtig: list[int]
    herkunft: Literal["loesungsblatt", "offiziell", "entwurf", "folie"]
    pruefung: Literal["belegt", "ungeprueft"]
    beleg: Source | None = None
    erklaerung: Text
    erklaerung_von: Literal["ki", "quelle", "manuell", "unbekannt"]


class Task(Format):
    schema_version: Literal[1] = 1
    kurs_id: ShortText
    klausur_id: ShortText
    aufgabe_id: ShortText
    revision: PositiveInt
    nummer: ShortText
    gruppe: Group | None = None
    typ: Literal["einfachwahl", "mehrfachwahl", "freitext", "rechnung", "wahl_offen"]
    frage: Text
    optionen: list[ShortText] = Field(default_factory=list, max_length=10)
    punkte: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    quelle: Source
    loesung: Key | None = None
    themen: list[Topic] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def check(self):
        choice = self.typ in ("einfachwahl", "mehrfachwahl", "wahl_offen")
        if choice != bool(self.optionen) or len(self.optionen) == 1 or len(set(self.optionen)) != len(self.optionen):
            raise ValueError("Format und Antwortoptionen passen nicht zusammen")
        if len({t.thema_id for t in self.themen}) != len(self.themen):
            raise ValueError("Doppelte Themenzuordnung")
        if self.loesung:
            key = self.loesung
            if key.pruefung == "belegt" and not key.beleg:
                raise ValueError("Fehlender Lösungsbeleg")
            ids = key.richtig
            if len(set(ids)) != len(ids) or any(i < 0 or i >= len(self.optionen) for i in ids):
                raise ValueError("Ungültiger Lösungsschlüssel")
            if choice and (not ids or self.typ == "wahl_offen" or (self.typ == "einfachwahl" and len(ids) != 1)):
                raise ValueError("Schlüssel passt nicht zum Wahlformat")
        return self


def kind(options, correct):
    if not options:
        return "freitext"
    if not correct:
        return "wahl_offen"
    return "einfachwahl" if len(correct) == 1 else "mehrfachwahl"


def draft_tasks(course_id: str, draft_id: str, revision: int, tasks: list[dict]) -> list[Task]:
    return [Task(kurs_id=course_id, klausur_id=draft_id, aufgabe_id=f"{course_id}:{draft_id}:{i}",
                 revision=1, nummer=str(i), typ="rechnung" if t.get("zahl") else kind(t["optionen"], t["richtig"]),
                 frage=t["frage"], themen=[Topic(thema_id=name, von="ki") for name in t.get("themen", [])],
                 optionen=t["optionen"], punkte=t["punkte"], quelle=Source(art="entwurf", layout_revision=revision),
                 loesung=Key(richtig=t["richtig"], erklaerung=t["loesung"], erklaerung_von="unbekannt",
                             herkunft="entwurf", pruefung="ungeprueft"))
            for i, t in enumerate(tasks, 1)]


def candidates(numbered: dict):
    """Ungeprüfte Treffer bleiben außerhalb des bewertbaren Pools."""
    for path, hits in numbered.items():
        for page, text in hits:
            yield {"quelle": Source(art="kandidat", pfad=path, seiten=[page]).model_dump(), "frage": text}


def original(course_id, exam, previous=None):
    old = {t["nummer"]: Task.model_validate(t) for t in (previous or [])}
    groups = {g.id: g for g in exam.gruppen}
    if len(groups) != len(exam.gruppen):
        raise ai.AIError("Doppelte Gruppen-ID")
    result = []
    for q in exam.aufgaben:
        prev = old.get(q.nummer)
        if any(t.frage == q.frage and t.nummer != q.nummer for t in old.values()) and (
                not prev or prev.frage != q.frage):
            raise ai.AIError("Geänderte Nummerierung prüfen und als eigene Klausur importieren")
        if q.gruppe_id and q.gruppe_id not in groups:
            raise ai.AIError("Unbekannte Aufgabengruppe")
        sol = q.loesung
        key = None
        if sol:
            key = Key(richtig=sol.richtig, herkunft=sol.herkunft, pruefung="belegt",
                      beleg=Source(art="original", pfad=sol.pfad, seiten=[sol.seite]),
                      erklaerung=sol.loesungsweg, erklaerung_von=sol.erklaerung_von)
        topics = q.themen
        if prev and (topics is None or (any(t.von == "manuell" for t in prev.themen)
                                       and not any(t.von == "manuell" for t in topics))):
            topics = prev.themen
        task = Task(kurs_id=course_id, klausur_id=exam.id, aufgabe_id=prev.aufgabe_id if prev else uuid4().hex,
                    revision=prev.revision if prev else 1, nummer=q.nummer, gruppe=groups.get(q.gruppe_id),
                    typ=q.typ or kind(q.optionen, sol and sol.richtig), frage=q.frage, optionen=q.optionen,
                    punkte=q.punkte, quelle=Source(art=exam.art, pfad=exam.pfad, ausschnitt=q.ausschnitt,
                                  seiten=[q.seite, *q.weitere_seiten]),
                    loesung=key, themen=topics or [])
        if prev and task.model_copy(update={"themen": prev.themen}) != prev:
            task.revision += 1
        result.append(task.model_dump(mode="json"))
    return result


def reference(task):
    return {k: task[k] for k in ("kurs_id", "klausur_id", "aufgabe_id", "revision", "themen")}


def course_id(data_dir, course):
    file = data_dir / "aufgabenkurse.json"
    with core.locked(file):
        ids = core.load_json(file, {})
        if course not in ids:
            ids[course] = uuid4().hex
            core.save_json(file, ids)
        return ids[course]


def rename_course(data_dir, old, new):
    file = data_dir / "aufgabenkurse.json"
    if file.exists():
        with core.locked(file):
            ids = core.load_json(file, {})
            if old in ids:
                ids[new] = ids.pop(old)
                core.save_json(file, ids)
