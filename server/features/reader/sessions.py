"""Lerneinheiten referenzieren Originalaufgaben, niemals Lösungskopien."""
from collections import Counter
from functools import lru_cache
from time import time
from uuid import uuid4

import ai
import core
from features.reader import learning, mock_exam, past_exams

FILE = "lerneinheiten.json"
DAYS = (1, 3, 7, 21)


def schedule(folder, course):
    events = core.load_json(folder / learning.FILE, {}).get(course, {})
    result = {}
    for e in sorted(events.values(), key=lambda event: event["zeit"]):
        if not e["aufgabe"] or (e["urteil"] == "offen" and not e["geraten"]):
            continue
        key = f"{e['aufgabe']}:{e['revision']}"
        previous = result.get(key)
        good = e["urteil"] == "richtig" and not e["geraten"]
        stage = 0
        if good and previous:
            stage = min(previous[0] + int(e["zeit"] >= previous[1]), len(DAYS) - 1)
        due = e["zeit"] + DAYS[stage] * 86400
        if good and previous and e["zeit"] < previous[1]:
            due = previous[1]
        result[key] = (stage, due, good)
    return result


def catalog(folder, course):
    exams = core.load_json(folder / past_exams.FILE_NAME, {}).get(course, {})
    history = schedule(folder, course)
    now = time()
    rows = {}
    for exam in exams.values():
        if not exam.get("pool"):
            continue
        for task in past_exams.questions(exam):
            if not task.get("optionen") or not task.get("richtig"):
                continue
            key = f"{task['aufgabe_id']}:{task['revision']}"
            last = history.get(key)
            rows[key] = (task, last, bool(last and last[1] <= now), exam["titel"])
    return rows


def topics(row):
    return [t["thema_id"] for t in row[0]["themen"]]


def choose(rows, topic="", only_due=False):
    frequency = Counter()
    for _exam, name in {(row[0]["klausur_id"], t) for row in rows.values() for t in topics(row)}:
        frequency[name] += 1
    weak = {t for row in rows.values() if row[1] and not row[1][2] for t in topics(row)}
    candidates = [k for k, row in rows.items() if (not topic or topic in topics(row))
                  and (row[2] or (not only_due and not row[1]))]
    # Bei gleichem Bedarf Themen abwechseln, häufige zuerst.
    counts = Counter()

    def rank(key):
        row = rows[key]
        labels = topics(row)
        return (not row[2], bool(row[1] and row[1][2]), max(counts[t] for t in labels or [""]),
                weak.isdisjoint(labels),
                -max((frequency[t] for t in labels), default=0), row[1][1] if row[1] else 0, key)

    selected = []
    while candidates and len(selected) < 30:
        key = min(candidates, key=rank)
        selected.append(key)
        candidates.remove(key)
        counts.update(topics(rows[key]) or [""])
    return selected


def search(folder, course, topic, due, limit):
    rows = catalog(folder, course)
    items = []
    for key in choose(rows, topic, due)[:limit]:
        task, _, ready, title = rows[key]
        items.append({"ref": key, "klausur": title, "faellig": ready,
                      **{k: task[k] for k in ("nummer", "seite", "gruppe", "frage", "optionen", "themen")
                         if k in task}})
    return {"aufgaben": items}


def validate(rows, refs):
    if not 1 <= len(refs) <= 30 or len(set(refs)) != len(refs) or not all(k in rows for k in refs):
        raise ai.AIError("Bitte 1 bis 30 verschiedene, aktuelle Originalaufgaben aus diesem Kurs wählen.")


def save(folder, course, title, refs):
    title = title.strip()
    if not title or len(title) > 90:
        raise ai.AIError("Titel mit 1 bis 90 Zeichen angeben.")
    validate(catalog(folder, course), refs)
    path = folder / FILE
    with core.locked(path):
        data = core.load_json(path, {})
        plans = data.setdefault(course, [])
        for plan in plans:
            if plan["titel"] == title and plan["refs"] == refs:
                return plan
        plan = {"id": uuid4().hex, "titel": title, "refs": refs}
        plans.insert(0, plan)
        core.save_json(path, data)
        return plan


def overview(folder, course, radar):
    rows = catalog(folder, course)
    by_topic = {}
    for row in rows.values():
        for label in set(topics(row)):
            stats = by_topic.setdefault(label, Counter())
            stats["faellig" if row[2] else "spaeter" if row[1] else "neu"] += 1
            if row[1] and not row[1][2]:
                stats["unsicher"] += 1
    for topic in radar["themen"]:
        topic["training"] = by_topic.get(topic["id"], {})
    plans = core.load_json(folder / FILE, {}).get(course, [])
    upcoming = [row[1][1] for row in rows.values() if row[1] and not row[2]]
    return {"naechste": min(upcoming, default=None),
            "faellig": sum(row[2] for row in rows.values()), "neu": sum(not row[1] for row in rows.values()),
            "plaene": [{"id": p["id"], "titel": p["titel"], "anzahl": len(p["refs"]),
                        "aktuell": all(k in rows for k in p["refs"])} for p in plans]}


def start(folder, course, plan_id, topic, minutes, due):
    rows = catalog(folder, course)
    if plan_id:
        plans = core.load_json(folder / FILE, {}).get(course, [])
        plan = next((p for p in plans if p["id"] == plan_id), None)
        if not plan:
            raise ai.AIError("Diese Einheit fehlt im Kurs.")
        refs, title = plan["refs"], plan["titel"]
    else:
        refs = choose(rows, topic, due)[:minutes // 3]
        title = "Heute lernen"
        if not refs:
            raise ai.AIError("Keine passenden neuen oder fälligen Aufgaben. Bitte Übersicht aktualisieren.")
    validate(rows, refs)
    return mock_exam._start_attempt(folder, course, 0, [rows[k][0] for k in refs],
                                    draft={"id": "lernen:" + plan_id, "titel": title}, mode="sofort")


def rename_course(folder, old, new):
    path = folder / FILE
    if path.exists() and old != new:
        with core.locked(path):
            data = core.load_json(path, {})
            if old in data:
                data.setdefault(new, []).extend(data.pop(old))
                core.save_json(path, data)


@lru_cache(maxsize=2)
def _available(path, stamp):
    """Nur Kursnamen puffern, damit die Startseite das Archiv nicht je Kurs neu liest."""
    return frozenset(name for name, exams in core.load_json(path, {}).items()
                     if any(q.get("optionen") and q.get("loesung") for exam in exams.values()
                            if exam.get("pool") for q in exam["aufgaben"]))


def available(folder, course):
    path = folder / past_exams.FILE_NAME
    try:
        info = path.stat()
    except FileNotFoundError:
        return False
    return course in _available(path, (info.st_ino, info.st_mtime_ns, info.st_size))
