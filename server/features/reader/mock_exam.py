"""Probeklausuren pro Kurs. Die Frist gilt serverseitig auch nach einem Neustart."""

import random
import time
from pathlib import Path
from uuid import uuid4

import ai
import core
from features.reader import logic

TASK_COUNT = 3
FILE_NAME = "probeklausuren.json"


def current(data_dir: Path, course: str) -> dict | None:
    return core.load_json(data_dir / FILE_NAME, {}).get(course)


def start(data_dir: Path, course: str, minutes: int, files: list[Path]) -> dict:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        previous = courses.get(course)
        if previous and previous["bewertung"] is None:
            raise ai.AIError("Diese Probeklausur muss zuerst ausgewertet werden")
        pool = {}
        for pattern in (logic.EXAM_PATH, logic.EXERCISE_PATH):
            for source, tasks in logic.numbered_tasks(course, "", files, pattern).items():
                for page, task in tasks:
                    pool.setdefault(task, f"{Path(source).name}, S. {page}")
        if not pool:
            raise ai.AIError("Keine nummerierten Aufgaben mit lesbarem Text in diesem Kurs gefunden")
        chosen = random.sample(list(pool), min(TASK_COUNT, len(pool)))
        attempt = {
            "id": uuid4().hex,
            "ende": time.time() + minutes * 60,
            "aufgaben": [{"frage": task, "quelle": pool[task]} for task in chosen],
            "antworten": [""] * len(chosen),
            "abgegeben": False,
            "bewertung": None,
        }
        courses[course] = attempt
        core.save_json(file, courses)
        return attempt


def _attempt(courses: dict, course: str, attempt_id: str) -> dict:
    attempt = courses.get(course)
    if not attempt or attempt["id"] != attempt_id:
        raise ai.AIError("Diese Probeklausur ist nicht mehr aktuell")
    return attempt


def save_answers(data_dir: Path, course: str, attempt_id: str, answers: list[str], *, submit: bool = False) -> dict:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        attempt = _attempt(courses, course, attempt_id)
        if not attempt["abgegeben"] and time.time() < attempt["ende"]:
            if len(answers) != len(attempt["aufgaben"]):
                raise ai.AIError("Die Anzahl der Antworten passt nicht zu den Aufgaben")
            attempt["antworten"] = answers
        if submit:
            attempt["abgegeben"] = True
        core.save_json(file, courses)
        return attempt


def evaluate(data_dir: Path, course: str, attempt_id: str, provider: str, model: str | None) -> dict:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        attempt = _attempt(courses, course, attempt_id)
        if attempt["bewertung"] is not None:
            return attempt
        if not attempt["abgegeben"] and time.time() < attempt["ende"]:
            raise ai.AIError("Gib die Probeklausur zuerst ab")
        pairs = list(zip(attempt["aufgaben"], attempt["antworten"], strict=True))
        answered = [(task, answer) for task, answer in pairs if answer.strip()]
        results = []
        if answered:
            prompt = "\n\n".join(f"<aufgabe>{task['frage']}</aufgabe>\n<antwort>{answer}</antwort>"
                                 for task, answer in answered)
            prompt += ("\n\nBewerte jede Antwort in der gegebenen Reihenfolge als richtig, teilweise oder falsch. "
                       "Gib eine kurze Rückmeldung und Musterantwort. "
                       "Sind Angaben unvollständig, setze urteil auf offen.")
            output = ai.complete(provider, logic.SYSTEM, prompt, logic.GRADE_SCHEMA, model)
            results = output.get("bewertung") if isinstance(output, dict) else None
            if (not isinstance(results, list) or len(results) != len(answered)
                    or any(not isinstance(item, dict) or item.get("urteil") not in logic.VERDICTS for item in results)):
                raise ai.AIFormatError("Die KI hat die Auswertung nicht vollständig geliefert. Erneut versuchen.")
        rated = iter(results)
        attempt["bewertung"] = [next(rated) if answer.strip() else
                                {"urteil": "offen", "rueckmeldung": "Keine Antwort abgegeben.", "musterantwort": ""}
                                for _, answer in pairs]
        attempt["abgegeben"] = True
        core.save_json(file, courses)
        return attempt


def rename_course(data_dir: Path, old: str, new: str) -> None:
    file = data_dir / FILE_NAME
    if file.exists():
        with core.locked(file):
            courses = core.load_json(file, {})
            if old in courses:
                courses[new] = courses.pop(old)
                core.save_json(file, courses)
