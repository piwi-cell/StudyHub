"""Lokale Bewertungen ohne Aufgaben- und Antworttexte."""
from collections import Counter
from pathlib import Path
from time import time

import ai
import core

FILE = "lernereignisse.json"
KINDS = ("Rechenfehler", "Verständnis", "Anwendung", "Flüchtigkeit", "Format", "Wissenslücke", "Unklar")


def record(folder: Path, course, attempt, i, grade):
    task = attempt["aufgaben"][i]
    key = f"{attempt['id']}-{i}"
    path = folder / FILE
    with core.locked(path):
        data = core.load_json(path, {})
        data.setdefault(course, {}).setdefault(key, {
            "zeit": time(), "aufgabe": task.get("aufgabe_id"), "revision": task.get("revision"),
            "themen": [t["thema_id"] for t in task.get("themen", [])],
            "urteil": grade["urteil"], "geraten": i in attempt.get("geraten", []),
            "fehlerart": grade.get("fehlerart"),
            **{key: grade[key] for key in ("fehlerart_von", "punkte", "max_punkte", "folgefehler_punkte")
               if key in grade},
        })
        core.save_json(path, data)


def forget(folder: Path, course: str, attempt: dict, i: int) -> None:
    """Ereignis entfernen, bevor eine Aufgabe nach einem Einspruch neu eingetragen wird."""
    path = folder / FILE
    with core.locked(path):
        data = core.load_json(path, {})
        if data.get(course, {}).pop(f"{attempt['id']}-{i}", None):
            core.save_json(path, data)


def summary(folder, course):
    events = core.load_json(folder / FILE, {}).get(course, {}).values()
    topics = {}
    kinds = Counter()
    for event in events:
        if event["fehlerart"]:
            kinds[event["fehlerart"]] += 1
        for topic in event["themen"] or ["ohne Zuordnung"]:
            row = topics.setdefault(topic, {"urteile": Counter(), "aufgaben": set(), "geraten": 0, "vermutet": 0})
            row["urteile"][event["urteil"]] += 1
            if event["aufgabe"] and event["urteil"] != "offen":
                row["aufgaben"].add(event["aufgabe"])
            row["geraten"] += int(event["geraten"])
            row["vermutet"] += int(event.get("zuordnung") == "vermutet")
    return {"ereignisse": len(events), "fehlerarten": dict(kinds),
            "themen": {k: {**v, "aufgaben": len(v["aufgaben"])} for k, v in topics.items()}}


def correct(folder, course, ident, i, kind):
    from features.reader import mock_exam

    file = folder / mock_exam.FILE_NAME
    with core.locked(file):
        data = core.load_json(file, {})
        a = data.get(course)
        if not a or a["id"] != ident or not 0 <= i < len(a["aufgaben"]) or kind not in KINDS:
            raise ai.AIError("Ungültige Fehlerzuordnung")
        grades = [a.get("sofortfeedback", {}).get(str(i))]
        if a["bewertung"]:
            grades.append(a["bewertung"][i])
        if not any(g and g["urteil"] in ("falsch", "teilweise") for g in grades):
            raise ai.AIError("Keine bewertete Fehlantwort")
        for grade in grades:
            if grade:
                grade.update(fehlerart=kind, fehlerart_von="manuell")
                record(folder, course, a, i, grade)
        path = folder / FILE
        with core.locked(path):
            events = core.load_json(path, {})
            events[course][f"{ident}-{i}"].update(fehlerart=kind, fehlerart_von="manuell")
            core.save_json(path, events)
        core.save_json(file, data)
    return {"fehlerart": kind}
