"""Kursbezogene Originalklausuren mit Seitenverweisen und optionalen belegten Lösungen."""

from pathlib import Path
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field, model_validator

import ai
import core
import deps
from features.reader import logic
from features.reader.exam_layout import MAX_TASKS, Format, ShortText

FILE_NAME = "altklausuren.json"
CoursePath = Annotated[str, Field(min_length=1, max_length=1000)]


class Solution(Format):
    pfad: CoursePath
    seite: int = Field(ge=1)
    richtig: list[int] = Field(min_length=1, max_length=10)
    loesungsweg: str = Field(min_length=1, max_length=3000)


class Question(Format):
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
    return exams[exam_id]


def listing(data_dir: Path, course: str) -> list[dict]:
    exams = core.load_json(data_dir / FILE_NAME, {}).get(course, {})
    return [{"id": exam["id"], "titel": exam["titel"], "aufgaben": len(exam["aufgaben"]),
             "belegt": sum(task["loesung"] is not None for task in exam["aufgaben"])}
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
    for task in exam.aufgaben:
        references = [(exam.pfad, task.seite)]
        if task.loesung:
            references.append((task.loesung.pfad, task.loesung.seite))
        for path, page in references:
            if not pages[path] or page > pages[path]:
                raise ai.AIError(f"PDF-Seite {page} ist nicht verfügbar: {path}")
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        exams = courses.setdefault(course, {})
        exams[exam.id] = exam.model_dump(mode="json", by_alias=True)
        core.save_json(file, courses)
    return {"altklausuren": listing(data_dir, course)}


def questions(exam: dict) -> list[dict]:
    tasks = []
    for question in exam["aufgaben"]:
        number, page = question["nummer"], question["seite"]
        original = {"nummer": number, "frage": question["frage"], "optionen": question["optionen"], "original": True,
                    "pfad": exam["pfad"], "seite": page, "quelle": f"{Path(exam['pfad']).name}, S. {page}"}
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
                sources = [exam, *(task["loesung"] for task in exam["aufgaben"] if task["loesung"])]
                for source in sources:
                    source["pfad"] = core.moved_path(source["pfad"], old, new) or source["pfad"]
            courses[new] = exams
            core.save_json(file, courses)
