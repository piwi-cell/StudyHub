"""Anbindung des Readers an den Lernplan (server/lernplan.py): Schrittarten und Belege der Klausur.

Der Reader meldet, was heute zu üben ist (fällige und neue Originalaufgaben, offene Fehler) und was über die Klausur
belegt ist (Format und Häufigkeit der Themen in den Originalklausuren des Kurses). Entwürfe aus Folien zählen nie.
"""

import core
import lernplan
from features.reader import logic, radar, sessions

FEATURE_ID = "reader"


def _dir():
    return core.APP_DIR / FEATURE_ID


def _originals(course: str) -> list[dict]:
    exams = core.load_json(_dir() / "altklausuren.json", {}).get(course, {})
    return [e for e in exams.values() if e.get("art") != "entwurf"]


def tasks(course: str) -> dict | None:
    rows = sessions.catalog(_dir(), course)
    due = sum(1 for row in rows.values() if row[2])
    new = sum(1 for row in rows.values() if not row[1])
    if not rows:
        return {"offen": 0, "text": "Noch keine Originalaufgaben im Kurs. Über den PDF-Einstieg lassen sich Aufgaben "
                                    "aus Folien oder Übungsblättern übernehmen.", "tab": "dokumente"}
    return {"offen": due + new, "text": f"{due} fällig, {new} neu: „Heute lernen“ im Tab Probeklausur",
            "tab": "probeklausur"}


def past_exams(course: str) -> dict | None:
    originals = _originals(course)
    if not originals:
        return {"offen": 0, "text": "Keine Originalklausur im Kurs. Diese Phase übt stattdessen Aufgaben breit.",
                "tab": None}
    return {"offen": len(originals), "text": f"{len(originals)} Originalklausuren zum Üben im Tab Probeklausur",
            "tab": "probeklausur"}


def mistakes(course: str) -> dict | None:
    open_ = len(logic.mistakes(_dir(), course=course, only_open=True))
    return {"offen": open_, "text": f"{open_} offene Fehler wiederholen" if open_ else "Keine offenen Fehler",
            "tab": None}


def evidence(course: str) -> list[dict]:
    originals = _originals(course)
    if not originals:
        return []
    total = sum(len(e["aufgaben"]) for e in originals)
    choice = sum(1 for e in originals for q in e["aufgaben"] if q.get("optionen"))
    items = [{"feld": "format", "status": "belegt", "quelle": f"{len(originals)} Original-Altklausur(en) im Kurs",
              "text": f"{choice} von {total} Aufgaben dort sind Multiple Choice. Gilt für die Vorjahre, das Format "
                      f"der kommenden Klausur kann abweichen."}]
    archive = radar.overview(_dir(), course)
    if archive["themen"]:
        top = ", ".join(f"{t['name']} ({len(t['quellen'])}/{archive['erfasst']})" for t in archive["themen"][:3])
        items.append({"feld": "schwerpunkte", "status": "belegt", "quelle": "Themen der Original-Altklausuren",
                      "text": f"Häufigste Themen (Klausuren mit dem Thema): {top}. Häufigkeit im Archiv, keine "
                              f"Prognose."})
    return items


def register() -> None:
    lernplan.register_signal("aufgaben", "Aufgaben üben", tasks, FEATURE_ID)
    lernplan.register_signal("altklausuren", "Altklausuren üben", past_exams, FEATURE_ID)
    lernplan.register_signal("fehler", "Fehler wiederholen", mistakes, FEATURE_ID)
    lernplan.register_evidence(evidence, FEATURE_ID)
