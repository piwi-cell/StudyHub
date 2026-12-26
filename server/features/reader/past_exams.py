"""Kursbezogene Originalklausuren mit Seitenverweisen und optionalen belegten Lösungen."""

from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field, model_validator

import ai
import core
import deps
from features.reader import logic, task_pool
from features.reader.exam_layout import MAX_TASKS, Format, ShortText

FILE_NAME = "altklausuren.json"
CoursePath = Annotated[str, Field(min_length=1, max_length=1000)]


class Solution(Format):
    herkunft: Literal["loesungsblatt", "offiziell", "folie"] = "loesungsblatt"
    erklaerung_von: Literal["ki", "quelle", "manuell", "unbekannt"] = "unbekannt"
    pfad: CoursePath
    seite: int = Field(ge=1)
    richtig: list[int] = Field(min_length=1, max_length=10)
    loesungsweg: str = Field(min_length=1, max_length=3000)


class Question(Format):
    ausschnitt: task_pool.Crop | None = None
    weitere_seiten: list[Annotated[int, Field(ge=1)]] = Field(default_factory=list, max_length=99)
    gruppe_id: ShortText | None = None
    typ: Literal["einfachwahl", "mehrfachwahl", "freitext", "rechnung"] | None = None
    punkte: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    themen: list[task_pool.Topic] | None = Field(default=None, max_length=30)
    nummer: ShortText
    seite: int = Field(ge=1)
    frage: str = Field(min_length=1, max_length=5000)
    optionen: list[ShortText] = Field(default_factory=list, max_length=10)
    loesung: Solution | None = None

    @model_validator(mode="after")
    def check_options(self):
        if self.optionen and (len(self.optionen) < 2 or len(set(self.optionen)) != len(self.optionen)):
            raise ValueError("Antwortoptionen müssen eindeutig sein")
        if self.loesung:
            chosen = self.loesung.richtig
            if len(set(chosen)) != len(chosen) or any(not 0 <= i < len(self.optionen) for i in chosen):
                raise ValueError("Lösungsschlüssel muss auf vorhandene Optionen verweisen (Indizes ab 0)")
        return self


class PastExam(Format):
    schema_version: Literal[1] = 1
    gruppen: list[task_pool.Group] = Field(default_factory=list, max_length=MAX_TASKS)
    art: Literal["original", "bearbeitet", "entwurf"] = "original"  # entwurf: KI-Übung aus Folien, keine Klausur
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")
    titel: ShortText
    pfad: CoursePath
    aufgaben: list[Question] = Field(min_length=1, max_length=MAX_TASKS)

    @model_validator(mode="after")
    def unique_numbers(self):
        if len({question.nummer for question in self.aufgaben}) != len(self.aufgaben):
            raise ValueError("Aufgabennummern müssen eindeutig sein")
        return self


def get(data_dir: Path, course: str, exam_id: str) -> dict:
    exams = core.load_json(data_dir / FILE_NAME, {}).get(course, {})
    if exam_id not in exams:
        raise ai.AIError("Diese Altklausur ist nicht im Kurs hinterlegt")
    if "pool" in exams[exam_id]:
        return exams[exam_id]
    # Bestehende Klausuren erst beim ersten Start ergänzen. Unter der Sperre erneut lesen.
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        entry = courses[course][exam_id]
        if "pool" not in entry:
            entry["pool"] = task_pool.original(task_pool.course_id(data_dir, course), PastExam.model_validate(entry))
            core.save_json(file, courses)
        return entry


def listing(data_dir: Path, course: str) -> list[dict]:
    exams = core.load_json(data_dir / FILE_NAME, {}).get(course, {})
    return [{"id": exam["id"], "titel": exam["titel"], "aufgaben": len(exam["aufgaben"]),
             "belegt": sum(task["loesung"] is not None for task in exam["aufgaben"]),
             **({"ki": True} if exam.get("art") == "entwurf" else {})}
            for exam in sorted(exams.values(), key=lambda item: item["titel"].casefold())]


def save(data_dir: Path, course: str, exam: PastExam, files: list[Path]) -> dict:
    available = {core.nfc(path.relative_to(core.MIRROR_DIR).as_posix()): path for path in files}
    sources = [exam, *(task.loesung for task in exam.aufgaben if task.loesung)]
    for source in sources:
        source.pfad = core.nfc(source.pfad)
        if (source.pfad not in available or not source.pfad.startswith(course + "/")
                or Path(source.pfad).suffix.lower() != ".pdf"):
            raise ai.AIError(f"PDF-Beleg fehlt im Kurs: {source.pfad}")
    pages = {}
    for path in {source.pfad for source in sources}:
        try:
            resolved = deps.mirror_path(available[path].relative_to(core.MIRROR_DIR).as_posix())
        except HTTPException:
            raise ai.AIError(f"PDF-Beleg fehlt im Kurs: {path}") from None
        if core.nfc(resolved.relative_to(core.MIRROR_DIR.resolve()).parts[0]) != course:
            raise ai.AIError(f"PDF-Beleg liegt in einem anderen Kurs: {path}")
        pages[path] = logic.page_count(resolved)
    if pages[exam.pfad] and any(q.ausschnitt for q in exam.aufgaben):
        from pypdf import PdfReader

        reader = PdfReader(available[exam.pfad])
        for q in exam.aufgaben:
            if q.ausschnitt and q.seite <= len(reader.pages):
                _check_crop(reader.pages[q.seite - 1], q.ausschnitt)
    for group in exam.gruppen:
        if max(group.seiten) > pages[exam.pfad]:
            raise ai.AIError("PDF-Seite der Gruppe fehlt")
    for task in exam.aufgaben:
        references = [(exam.pfad, page) for page in [task.seite, *task.weitere_seiten]]
        if task.loesung:
            references.append((task.loesung.pfad, task.loesung.seite))
        for path, page in references:
            if not pages[path] or page > pages[path]:
                raise ai.AIError(f"PDF-Seite {page} ist nicht verfügbar: {path}")
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        exams = courses.setdefault(course, {})
        previous = exams.get(exam.id, {}).get("pool", [])
        if previous and {t["nummer"] for t in previous} - {q.nummer for q in exam.aufgaben}:
            raise ai.AIError("Fehlende oder geänderte Aufgabennummern. Bitte als eigene Klausur importieren.")
        try:
            pool = task_pool.original(task_pool.course_id(data_dir, course), exam, previous)
        except ValueError as error:
            raise ai.AIError("Ungültiges Aufgabenformat oder Themenzuordnung") from error
        entry = exam.model_dump(mode="json")
        for question, item in zip(entry["aufgaben"], pool, strict=True):
            question["themen"] = item["themen"]
        exams[exam.id] = {**entry, "pool": pool}
        core.save_json(file, courses)
    return {"altklausuren": listing(data_dir, course)}


def questions(exam: dict) -> list[dict]:
    tasks = []
    for question, entry in zip(exam["aufgaben"], exam["pool"], strict=True):
        number, page = question["nummer"], question["seite"]
        original = {"nummer": number, "frage": question["frage"], "optionen": question["optionen"], "original": True,
                    "pfad": exam["pfad"], "seite": page, "quelle": f"{Path(exam['pfad']).name}, S. {page}"}
        if exam.get("art") == "entwurf":
            original.update(herkunft="folie", quelle=f"KI-Übung nach Folie {page} von {Path(exam['pfad']).name}")
        original.update(task_pool.reference(entry))
        if question.get("ausschnitt"):
            original["ausschnitt"] = question["ausschnitt"]
        if entry["gruppe"]:
            original["gruppe"] = {"id": f"{exam['id']}:{entry['gruppe']['id']}", "kontext": entry["gruppe"]["kontext"]}
        if entry["gruppe"] or question.get("weitere_seiten"):
            original["seiten"] = list(dict.fromkeys([
                *(entry["gruppe"] or {}).get("seiten", []), *entry["quelle"]["seiten"]]))
        if entry["punkte"] is not None:
            original["punkte"] = entry["punkte"]
        solution = question["loesung"]
        if solution:
            original.update(richtig=solution["richtig"], loesung=solution["loesungsweg"],
                            loesungsquelle={"pfad": solution["pfad"], "seite": solution["seite"]})
        tasks.append(original)
    return tasks


def rename_course(data_dir: Path, old: str, new: str) -> None:
    file = data_dir / FILE_NAME
    if not file.exists():
        return
    with core.locked(file):
        courses = core.load_json(file, {})
        if old in courses:
            exams = courses.pop(old)
            for exam in exams.values():
                for item in exam.get("pool", []):
                    refs = [item["quelle"]]
                    if item["loesung"]:
                        refs.append(item["loesung"]["beleg"])
                    for ref in refs:
                        ref["pfad"] = core.moved_path(ref["pfad"], old, new) or ref["pfad"]
                sources = [exam, *(task["loesung"] for task in exam["aufgaben"] if task["loesung"])]
                for source in sources:
                    source["pfad"] = core.moved_path(source["pfad"], old, new) or source["pfad"]
            courses[new] = exams
            core.save_json(file, courses)

def _check_crop(page, crop):
    if page.rotation or crop.oben > float(page.mediabox.height):
        raise ai.AIError("PDF-Ausschnitt außerhalb der Seite oder gedrehte Vorlage")


def excerpt(path: Path, number: int, crop: task_pool.Crop) -> bytes:
    """Nur die Aufgabenseite ausgeben, auch bei einer Sammeldatei mit Lösungsteil."""
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(path)
    if not 1 <= number <= len(reader.pages):
        raise ai.AIError("PDF-Seite fehlt")
    page = reader.pages[number - 1]
    _check_crop(page, crop)
    writer = PdfWriter()
    copy = writer.add_page(page, excluded_keys=["/Annots"])
    bottom = float(copy.mediabox.bottom)
    copy.cropbox.bottom = bottom + crop.unten
    copy.cropbox.top = bottom + crop.oben
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def read_pool(data_dir: Path, course: str, exam_id: str) -> dict:
    exams = core.load_json(data_dir / FILE_NAME, {}).get(course, {})
    if exam_id not in exams:
        raise ai.AIError("Diese Altklausur ist nicht im Kurs hinterlegt")
    exam = exams[exam_id]
    if "pool" not in exam:
        raise ai.AIError("Ältere Klausur vor dem Lesen einmal öffnen oder erneut importieren")
    return {"schema_version": 1, "titel": exam["titel"],
            "aufgaben": [{k: v for k, v in task.items() if k != "loesung"} for task in exam["pool"]]}
