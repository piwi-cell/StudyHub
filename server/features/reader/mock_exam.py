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
    pool = {}
    for pattern in (logic.EXAM_PATH, logic.EXERCISE_PATH):
        for source, tasks in logic.numbered_tasks(course, "", files, pattern).items():
            for page, task in tasks:
                pool.setdefault(task, {"frage": task, "pfad": source, "seite": page,
                                       "quelle": f"{Path(source).name}, S. {page}"})
    if not pool:
        raise ai.AIError("Keine nummerierten Aufgaben mit lesbarem Text in diesem Kurs gefunden")
    chosen = random.sample(list(pool), min(TASK_COUNT, len(pool)))
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        previous = courses.get(course)
        if previous and previous["bewertung"] is None:
            raise ai.AIError("Diese Probeklausur muss zuerst ausgewertet werden")
        attempt = {
            "id": uuid4().hex,
            "ende": time.time() + minutes * 60,
            "aufgaben": [pool[task] for task in chosen],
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
    attempt = _attempt(core.load_json(file, {}), course, attempt_id)
    # Nur dieselbe Auswertung serialisieren, während andere Kurse die gemeinsame Datei nutzen können.
    with core.locked(data_dir / f"auswertung-{attempt['id']}"):
        with core.locked(file):
            courses = core.load_json(file, {})
            course, attempt = _find_attempt(courses, course, attempt_id)
            if attempt["bewertung"] is not None:
                return attempt
            if not attempt["abgegeben"] and time.time() < attempt["ende"]:
                raise ai.AIError("Gib die Probeklausur zuerst ab")
            attempt["abgegeben"] = True
            core.save_json(file, courses)
        rated = _grade(attempt, provider, model)
        with core.locked(file):
            courses = core.load_json(file, {})
            _, attempt = _find_attempt(courses, course, attempt_id)
            for task, verdict, answer in zip(attempt["aufgaben"], rated, attempt["antworten"], strict=True):
                if task.get("pfad") and verdict["urteil"] in ("falsch", "teilweise"):
                    feedback = {"rueckmeldung": "", "musterantwort": "", **verdict}
                    logic.record_mistakes(data_dir, task["pfad"], [task], [feedback], [answer], attempt_id=attempt_id)
            attempt["bewertung"] = rated
            core.save_json(file, courses)
            return attempt


def _find_attempt(courses: dict, course: str, attempt_id: str) -> tuple[str, dict]:
    """Eine laufende Auswertung übersteht auch die Umbenennung ihres Kurses."""
    for name, attempt in courses.items():
        if attempt["id"] == attempt_id:
            return name, attempt
    return course, _attempt(courses, course, attempt_id)


def _grade(attempt: dict, provider: str, model: str | None) -> list[dict]:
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
    unanswered = {"urteil": "offen", "rueckmeldung": "Keine Antwort abgegeben.", "musterantwort": ""}
    return [next(rated) if answer.strip() else unanswered for _, answer in pairs]


def rename_course(data_dir: Path, old: str, new: str) -> None:
    file = data_dir / FILE_NAME
    if file.exists():
        with core.locked(file):
            courses = core.load_json(file, {})
            if old in courses:
                attempt = courses.pop(old)
                for task in attempt["aufgaben"]:
                    if task.get("pfad"):
                        task["pfad"] = core.moved_path(task["pfad"], old, new) or task["pfad"]
                courses[new] = attempt
                core.save_json(file, courses)
