"""Probeklausuren pro Kurs. Die Frist gilt serverseitig auch nach einem Neustart."""

import html
import random
import time
from pathlib import Path
from uuid import uuid4

import ai
import core
from features.reader import exam_layout, grading, learning, logic, past_exams, profiles, task_pool
from features.reader.resume import Resume

TASK_COUNT = 3
FILE_NAME = "probeklausuren.json"
HISTORY_FILE = "probeklausur-verlauf.json"
MAX_HISTORY = 200


def current(data_dir: Path, course: str) -> dict | None:
    return core.load_json(data_dir / FILE_NAME, {}).get(course)


def start(data_dir: Path, course: str, minutes: int, files: list[Path]) -> dict:
    pool = {}
    for pattern in (logic.EXAM_PATH, logic.EXERCISE_PATH):
        hits = logic.numbered_tasks(course, "", files, pattern)
        for candidate in task_pool.candidates(hits):
            source = candidate["quelle"]["pfad"]
            page = candidate["quelle"]["seiten"][0]
            text = candidate["frage"]
            pool.setdefault(text, {"frage": text, "pfad": source, "seite": page,
                                   "quelle": f"{Path(source).name}, S. {page}"})
    if not pool:
        raise ai.AIError("Keine nummerierten Aufgaben mit lesbarem Text in diesem Kurs gefunden")
    chosen = random.sample(list(pool), min(TASK_COUNT, len(pool)))
    return _start_attempt(data_dir, course, minutes, [pool[task] for task in chosen])


def start_from_layout(data_dir: Path, course: str, config: dict, revision: int, draft_id: str | None = None,
                      *, mode: str = "klausur") -> dict:
    if revision != config["revision"]:
        raise ai.AIError("Das Klausurlayout wurde geändert. Lade es neu, bevor du startest.")
    if not config.get("layout") or not exam_layout.drafts(config):
        raise ai.AIError("Es fehlt ein belegtes Klausurlayout oder ein passender Entwurf aus dem KI-Client")
    draft = exam_layout.pick(config, draft_id)
    layout = exam_layout.Layout.model_validate(config["layout"])
    tasks = exam_layout.tasks_of(config, draft)
    pool = task_pool.draft_tasks(task_pool.course_id(data_dir, course), draft["id"], revision, tasks)
    for task, entry in zip(tasks, pool, strict=True):
        task.update(task_pool.reference(entry.model_dump()))
    return _start_attempt(data_dir, course, layout.minuten, tasks, revision=revision, points=layout.punkte,
                          draft=draft, mode=mode)


def start_past_exam(data_dir: Path, course: str, exam_id: str) -> dict:
    exam = past_exams.get(data_dir, course, exam_id)
    draft = {"id": f"alt:{exam_id}", "titel": exam["titel"]}
    return _start_attempt(data_dir, course, 0, past_exams.questions(exam), draft=draft, mode="sofort")


def start_tasks(data_dir: Path, course: str, tasks: list[dict], title: str) -> dict:
    """Übung aus fertigen Aufgaben (z. B. dem gemeinsamen Aufgabenpool), ohne Zeitlimit."""
    return _start_attempt(data_dir, course, 0, tasks, draft={"id": "pool", "titel": title}, mode="sofort")


def retry_mistakes(data_dir: Path, course: str, attempt_id: str) -> dict:
    attempt = _attempt(core.load_json(data_dir / FILE_NAME, {}), course, attempt_id)
    if attempt["bewertung"] is None:
        raise ai.AIError("Werte zuerst diesen Versuch aus")
    missed = [task for i, (task, result) in enumerate(zip(attempt["aufgaben"], attempt["bewertung"], strict=True))
              if i in attempt.get("geraten", []) or result["urteil"] in ("falsch", "teilweise")]
    if not missed:
        raise ai.AIError("In diesem Versuch gibt es keine Fehler zum Üben")
    draft = {"id": attempt.get("entwurf_id"), "titel": "Meine Fehler üben"}
    return _start_attempt(data_dir, course, 0, missed, draft=draft, mode="sofort", previous_id=attempt_id,
                          repeat=True)


def _start_attempt(data_dir: Path, course: str, minutes: int, tasks: list[dict], *,
                   revision: int | None = None, points: int | None = None, draft: dict | None = None,
                   mode: str = "klausur", previous_id: str | None = None, repeat: bool = False) -> dict:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        previous = courses.get(course)
        if previous_id is not None:
            _attempt(courses, course, previous_id)
        if previous and previous["bewertung"] is None:
            raise ai.AIError("Diese Probeklausur muss zuerst ausgewertet werden")
        attempt = {
            "id": uuid4().hex,
            "ende": time.time() + minutes * 60 if mode == "klausur" else None,
            "modus": mode,
            "aufgaben": tasks,
            "antworten": [""] * len(tasks),
            "abgegeben": False,
            "bewertung": None,
        }
        if repeat:
            attempt["fehleruebung"] = True
        if revision is not None:
            attempt.update(layout_revision=revision, gesamtpunkte=points)
        if draft is not None:
            attempt.update(entwurf_id=draft["id"], titel=draft["titel"])
        courses[course] = attempt
        core.save_json(file, courses)
        return attempt


def _attempt(courses: dict, course: str, attempt_id: str) -> dict:
    attempt = courses.get(course)
    if not attempt or attempt["id"] != attempt_id:
        raise ai.AIError("Diese Probeklausur ist nicht mehr aktuell")
    return attempt


def save_answers(data_dir: Path, course: str, attempt_id: str, answers: list[str], *,
                 submit: bool = False, guesses: list[int] | None = None) -> dict:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        attempt = _attempt(courses, course, attempt_id)
        if not attempt["abgegeben"] and not _expired(attempt):
            if len(answers) != len(attempt["aufgaben"]):
                raise ai.AIError("Die Anzahl der Antworten passt nicht zu den Aufgaben")
            if guesses is not None:
                if any(not 0 <= i < len(answers) for i in guesses):
                    raise ai.AIError("Ungültige Aufgabennummer")
                attempt["geraten"] = sorted(set(guesses))
            checked = attempt.get("sofortfeedback", {})
            attempt["antworten"] = [old if str(i) in checked else new
                                    for i, (old, new) in enumerate(zip(attempt["antworten"], answers, strict=True))]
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
            if not attempt["abgegeben"] and not _expired(attempt):
                raise ai.AIError("Gib die Probeklausur zuerst ab")
            attempt["abgegeben"] = True
            core.save_json(file, courses)
        checked = attempt.get("sofortfeedback", {})
        pending = [i for i in range(len(attempt["aufgaben"])) if str(i) not in checked]
        resume = Resume(data_dir)  # nach einem Abbruch nur Fehlendes nachfragen
        try:
            remainder = _grade(attempt, provider, model, numbers=pending, rules=profiles.grading_rules(course),
                               resume=resume, drawings=_drawings(data_dir, attempt))
        except ai.AIError:
            if attempt.get("papier"):  # Abschrift bleibt korrigierbar, bis eine Bewertung vorliegt
                _reopen(file, course, attempt_id)
            raise
        results = iter(remainder)
        rated = [checked[str(i)] if str(i) in checked else next(results) for i in range(len(attempt["aufgaben"]))]
        with core.locked(file):
            courses = core.load_json(file, {})
            current_course, attempt = _find_attempt(courses, course, attempt_id)
            for i in pending:
                if _record_feedback(data_dir, current_course, attempt, i, rated[i]):
                    rated[i]["fehlerpool"] = True
            attempt["bewertung"] = rated
            if attempt.get("modus") != "sofort":
                attempt["verdeckt"] = True  # erst auspacken, vorher nennt die Oberfläche kein Ergebnis
            core.save_json(file, courses)
            _record_history(data_dir, current_course, attempt)
            resume.done()
            return attempt


def appeal(data_dir: Path, course: str, attempt_id: str, number: int, answer: str | None, reason: str,
           provider: str, model: str | None) -> dict:
    """Eine Aufgabe nach dem Auspacken neu bewerten. Die neue Bewertung zählt, auch wenn sie niedriger ausfällt.
    Ändert sie sich, werden spätere Unterfragen desselben Falls auf Folgefehler geprüft."""
    file = data_dir / FILE_NAME
    with core.locked(data_dir / f"auswertung-{attempt_id}"):
        attempt = _attempt(core.load_json(file, {}), course, attempt_id)
        if not attempt["bewertung"] or attempt.get("verdeckt") or attempt.get("modus") == "sofort":
            raise ai.AIError("Einspruch geht erst, wenn das Ergebnis ausgepackt ist")
        if not 0 <= number < len(attempt["aufgaben"]):
            raise ai.AIError("Diese Aufgabe gibt es in diesem Versuch nicht")
        old_answer, before = attempt["antworten"][number], attempt["bewertung"][number]
        # Nur eine Abschrift lässt sich nachträglich berichtigen, eine getippte Antwort war so gemeint
        answer = old_answer if answer is None or not attempt.get("papier") else answer.strip()
        reason = reason.strip()
        if answer == old_answer and not reason:
            raise ai.AIError("Berichtige die Abschrift oder begründe, was an der Bewertung nicht stimmt")
        task = attempt["aufgaben"][number]
        if reason and answer == old_answer and (task.get("optionen") or task.get("zahl")):
            raise ai.AIError("Diese Aufgabe wird ohne KI verglichen. Berichtige die Antwort, falls sie falsch "
                             "gelesen ist")
        if task.get("original") and "richtig" not in task:
            raise ai.AIError("Zu dieser Aufgabe ist kein belegter Lösungsschlüssel hinterlegt")
        others = {str(i): grade for i, grade in enumerate(attempt["bewertung"]) if i != number}
        review = {**attempt, "sofortfeedback": others,
                  "antworten": [answer if i == number else a for i, a in enumerate(attempt["antworten"])]}
        if reason:
            note = grading.appeal_note(reason, before)
            # Ohne Punkteschema kennt die Bewertung nur Frage und Antwort
            extra = {"einspruch": note} if task.get("punkteschema") else {"frage": f"{task['frage']}\n\n{note}"}
            review["aufgaben"] = [{**t, **extra} if i == number else t for i, t in enumerate(attempt["aufgaben"])]
        resume = Resume(data_dir)  # scheitert die Folgeprüfung, wird die neue Bewertung nicht noch einmal gefragt
        grade, = _grade(review, provider, model, numbers=[number], rules=profiles.grading_rules(course),
                        resume=resume, drawings=_drawings(data_dir, attempt))
        first = before.get("einspruch", {}).get("vorher", _brief(before))
        grade["einspruch"] = {"zeit": time.time(), "grund": reason, "vorher": first}
        changed = {number: grade}
        if answer != old_answer or _scores(grade) != _scores(before):
            changed |= _follow_ups(data_dir, course, {**attempt, "antworten": review["antworten"]}, changed,
                                   provider, model, resume)
        with core.locked(file):
            courses = core.load_json(file, {})
            course, attempt = _find_attempt(courses, course, attempt_id)
            for i, new in changed.items():
                _replace_grade(data_dir, course, attempt, i, new, answer if i == number else attempt["antworten"][i])
            core.save_json(file, courses)
            _record_history(data_dir, course, attempt)
            resume.done()
            return attempt


def _brief(grade: dict) -> dict:
    return {key: grade.get(key) for key in ("urteil", "punkte")}


def _scores(grade: dict) -> tuple:
    """Was an einer Bewertung zählt, ohne die Texte der KI."""
    return (grade["urteil"], grade.get("punkte"),
            [(step["punkte"], step["folgefehler"]) for step in grade.get("schritte", [])])


def _follow_ups(data_dir: Path, course: str, attempt: dict, changed: dict[int, dict], provider: str,
                model: str | None, resume: Resume) -> dict[int, dict]:
    """Spätere Unterfragen desselben Falls nach einem Einspruch neu prüfen. Liefert nur geänderte Bewertungen.
    Auswahl- und Zahlenaufgaben kennen keine Folgefehler und bleiben, wie sie sind."""
    tasks, number = attempt["aufgaben"], next(iter(changed))
    case = grading.group_id(tasks[number])
    later = [i for i in range(number + 1, len(tasks)) if case and grading.group_id(tasks[i]) == case
             and tasks[i].get("punkteschema") and attempt["antworten"][i].strip()]
    if not later:
        return {}
    old = attempt["bewertung"]
    notes = {i: {"einspruch": grading.follow_up_note(grading.task_name(tasks[i], i), old[i])} for i in later}
    review = {
        **attempt, "aufgaben": [{**task, **notes.get(i, {})} for i, task in enumerate(tasks)],
        "sofortfeedback": {str(i): changed.get(i, grade) for i, grade in enumerate(old) if i not in later}}
    rated = _grade(review, provider, model, numbers=later, rules=profiles.grading_rules(course), resume=resume,
                   drawings=_drawings(data_dir, attempt))
    found = {}
    for i, grade in zip(later, rated, strict=True):
        if _scores(grade) == _scores(old[i]):
            continue
        if old[i].get("einspruch"):
            grade["einspruch"] = old[i]["einspruch"]
        if old[i].get("fehlerart_von") == "manuell" and grade["urteil"] != "richtig":
            grade.update(fehlerart=old[i]["fehlerart"], fehlerart_von="manuell")
        grade["folgepruefung"] = {"zeit": time.time(), "aufgabe": grading.task_name(tasks[number], number),
                                  "vorher": _brief(old[i])}
        found[i] = grade
    return found


def _replace_grade(data_dir: Path, course: str, attempt: dict, i: int, grade: dict, answer: str) -> None:
    """Neue Bewertung eintragen und die alte aus Fehlerliste und Lernereignissen zurücknehmen."""
    task = attempt["aufgaben"][i]
    if attempt["bewertung"][i]["urteil"] in ("falsch", "teilweise"):
        path = task.get("pfad") or f"{course}/Probeklausur"
        logic.withdraw_mistake(data_dir, path, _with_case(task), attempt["id"])
    learning.forget(data_dir, course, attempt, i)
    attempt["antworten"][i] = answer
    if _record_feedback(data_dir, course, attempt, i, grade):
        grade["fehlerpool"] = True
    attempt["bewertung"][i] = grade


def _drawings(data_dir: Path, attempt: dict) -> dict[int, list[Path]]:
    """Seitenbilder zu Antworten mit Zeichnung: Eine Beschreibung in Worten reicht zum Bewerten nicht."""
    reading = (attempt.get("papier") or {}).get("lesung") or {"antworten": []}
    folder = data_dir / "klausuren" / attempt["id"] / "seiten"
    return {i: [folder / f"{page:02}.jpg" for page in row["bilder"]]
            for i, row in enumerate(reading["antworten"]) if row.get("zeichnung") and row["bilder"]}


def _reopen(file: Path, course: str, attempt_id: str) -> None:
    with core.locked(file):
        courses = core.load_json(file, {})
        _find_attempt(courses, course, attempt_id)[1]["abgegeben"] = False
        core.save_json(file, courses)


def _expired(attempt: dict) -> bool:
    return attempt["ende"] is not None and time.time() >= attempt["ende"]


def feedback(data_dir: Path, course: str, attempt_id: str, number: int, answer: str,
             provider: str, model: str | None) -> dict:
    file = data_dir / FILE_NAME
    attempt = _attempt(core.load_json(file, {}), course, attempt_id)
    with core.locked(data_dir / f"auswertung-{attempt['id']}"):
        with core.locked(file):
            courses = core.load_json(file, {})
            _, attempt = _find_attempt(courses, course, attempt_id)
            if attempt.get("modus") != "sofort":
                raise ai.AIError("Im Klausurmodus erscheint Feedback erst nach der Abgabe")
            if not 0 <= number < len(attempt["aufgaben"]):
                raise ai.AIError("Diese Aufgabe gibt es in diesem Versuch nicht")
            key = str(number)
            if key in attempt.get("sofortfeedback", {}):
                return attempt
            if attempt["abgegeben"]:
                raise ai.AIError("Dieser Übungsversuch wurde bereits abgegeben")
            if not answer.strip():
                raise ai.AIError("Gib zuerst eine Antwort ein oder wähle eine Option")
            attempt["antworten"][number] = answer
        grade, = _grade(attempt, provider, model, numbers=[number], rules=profiles.grading_rules(course))
        with core.locked(file):
            courses = core.load_json(file, {})
            current_course, attempt = _find_attempt(courses, course, attempt_id)
            if attempt["abgegeben"]:
                raise ai.AIError("Dieser Übungsversuch wurde inzwischen abgegeben")
            attempt["antworten"][number] = answer
            if _record_feedback(data_dir, current_course, attempt, number, grade):
                grade["fehlerpool"] = True
            attempt.setdefault("sofortfeedback", {})[key] = grade
            core.save_json(file, courses)
            return attempt


def _record_feedback(data_dir: Path, course: str, attempt: dict, number: int, grade: dict) -> bool:
    learning.record(data_dir, course, attempt, number, grade)
    wrong = grade["urteil"] in ("falsch", "teilweise")
    if not wrong and not (attempt.get("fehleruebung") and grade["urteil"] == "richtig"):
        return False
    task = attempt["aufgaben"][number]
    path = task.get("pfad") or f"{course}/Probeklausur"
    item = {"seite": None, "quelle": "Probeklausur", **task}
    answer = attempt["antworten"][number]
    options = task.get("optionen", [])
    if options:
        selected = set(answer.split(","))
        answer = ", ".join(option for i, option in enumerate(options) if str(i) in selected)
    item["frage"] = _with_case(task)  # die Fehlerliste zeigt Aufgaben einzeln, der Fall gehört dort dazu
    verdict = {"rueckmeldung": "", "musterantwort": "", **grade}
    logic.record_mistakes(data_dir, path, [item], [verdict], [answer], attempt_id=attempt["id"])
    return True


def percent(attempt: dict, follow_up: bool = True) -> int:
    """Ergebnis in Prozent. follow_up=False zieht Punkte ab, die es nur als Folgefehler gab."""
    rated = attempt["bewertung"]
    if attempt.get("gesamtpunkte"):
        return round(100 * points(attempt, follow_up) / attempt["gesamtpunkte"])
    return round(100 * sum(item["urteil"] == "richtig" for item in rated) / max(1, len(rated)))


def points(attempt: dict, follow_up: bool = True) -> float:
    return sum(max(0, item.get("punkte", 0) - (0 if follow_up else item.get("folgefehler_punkte", 0)))
               for item in attempt["bewertung"])


def reveal(data_dir: Path, course: str, attempt_id: str) -> dict:
    """Ergebnis auspacken."""
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        attempt = _attempt(courses, course, attempt_id)
        if attempt["bewertung"] is None:
            raise ai.AIError("Diese Probeklausur ist noch nicht ausgewertet")
        attempt["verdeckt"] = False
        core.save_json(file, courses)
        return attempt


def ranking(data_dir: Path, course: str) -> list[dict]:
    """Eigene Klausuren dieses Kurses, älteste zuerst. Ohne Übungen und ohne ein noch verdecktes Ergebnis."""
    attempt = current(data_dir, course)
    hidden = attempt["id"] if attempt and attempt.get("verdeckt") else None
    rows = core.load_json(data_dir / HISTORY_FILE, {}).get(course, [])
    return [{"prozent_ohne": row["prozent"], **row} for row in rows if row.get("modus") != "sofort"
            and row["id"] != hidden]


def _record_history(data_dir: Path, course: str, attempt: dict) -> None:
    """Je ausgewertetem Versuch eine Zeile; der laufende Versuch selbst wird beim nächsten Start überschrieben."""
    file = data_dir / HISTORY_FILE
    with core.locked(file):
        history = core.load_json(file, {})
        known = history.get(course, [])
        first = next((row["zeit"] for row in known if row["id"] == attempt["id"]), time.time())
        rows = [row for row in known if row["id"] != attempt["id"]]
        rows.append({"id": attempt["id"], "entwurf_id": attempt.get("entwurf_id"), "zeit": first,
                     "prozent": percent(attempt), "prozent_ohne": percent(attempt, follow_up=False),
                     "titel": attempt.get("titel"), "modus": attempt.get("modus", "klausur")})
        history[course] = rows[-MAX_HISTORY:]
        core.save_json(file, history)


def overview(data_dir: Path, course: str, drafts: list[dict], attempt: dict | None) -> list[dict]:
    """Eine Kachel je Entwurf: Versuche, bestes und letztes Ergebnis, laufender Versuch."""
    rows = ranking(data_dir, course)
    tiles = []
    for draft in drafts:
        own = [row for row in rows if row["entwurf_id"] == draft["id"]]
        running = bool(attempt and attempt.get("entwurf_id") == draft["id"] and attempt["bewertung"] is None)
        answered = sum(bool(answer.strip()) for answer in attempt["antworten"]) if running else 0
        tiles.append({**draft, "versuche": len(own), "letzter": own[-1]["prozent"] if own else None,
                      "bester": max((row["prozent"] for row in own), default=None),
                      "laufend": running, "beantwortet": answered,
                      "gesamt": len(attempt["aufgaben"]) if running else draft["aufgaben"]})
    return tiles


def _find_attempt(courses: dict, course: str, attempt_id: str) -> tuple[str, dict]:
    """Eine laufende Auswertung übersteht auch die Umbenennung ihres Kurses."""
    for name, attempt in courses.items():
        if attempt["id"] == attempt_id:
            return name, attempt
    return course, _attempt(courses, course, attempt_id)


def _grade(attempt: dict, provider: str, model: str | None, *, numbers: list[int] | None = None,
           rules: list[str] | None = None, resume: Resume | None = None,
           drawings: dict[int, list[Path]] | None = None) -> list[dict]:
    """Bewertet die Aufgaben `numbers` (sonst alle). Schon geprüfte Unterfragen dienen als Kontext für Folgefehler."""
    tasks, answers = attempt["aufgaben"], attempt["antworten"]
    numbers = list(range(len(tasks))) if numbers is None else numbers
    rubric = [i for i in numbers if tasks[i].get("punkteschema") and answers[i].strip()]
    simple = [i for i in numbers if i not in rubric]
    done = dict(zip(simple, _grade_simple([(tasks[i], answers[i]) for i in simple], provider, model), strict=True))
    if rubric:
        known = {int(i): grade for i, grade in attempt.get("sofortfeedback", {}).items()} | done
        done |= grading.rubric_grades(tasks, answers, rubric, known, provider, model, rules or [], resume,
                                      drawings)
    return [done[i] for i in numbers]


def _grade_simple(pairs: list[tuple[dict, str]], provider: str, model: str | None) -> list[dict]:
    """Auswahl und Zahlen lokal, Freitext ohne Punkteschema als richtig, teilweise oder falsch."""
    answered = [(task, answer) for task, answer in pairs if answer.strip() and not task.get("optionen")
                and not task.get("original") and not task.get("zahl")]
    results = []
    if answered:
        def safe(task, text):  # Aufgaben anderer Nutzer dürfen den Aufbau der Anfrage nicht verändern
            return html.escape(text, quote=False) if task.get("geteilt") else text

        prompt = "\n\n".join(
            f"<aufgabe>{safe(task, _with_case(task))}</aufgabe>\n<antwort>{answer}</antwort>\n"
            f"<erwartung>{safe(task, task.get('loesung', ''))}</erwartung>" for task, answer in answered
        )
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
    grades = []
    for task, answer in pairs:
        if task.get("original") and "richtig" not in task:
            grade = {"urteil": "offen", "musterantwort": "",
                     "rueckmeldung": "Für diese Aufgabe ist kein belegter Lösungsschlüssel hinterlegt."}
        elif task.get("optionen"):
            choice = set(answer.split(","))
            expected = {str(n) for n in task["richtig"]}
            options = ", ".join(task["optionen"][number] for number in task["richtig"])
            grade = {"urteil": "richtig" if choice == expected else "falsch",
                     "rueckmeldung": "Richtige Auswahl." if choice == expected else "Die Auswahl stimmt nicht.",
                     "musterantwort": f"{options}. {task['loesung']}"}
            if not answer.strip():
                grade.update(urteil="offen", rueckmeldung=unanswered["rueckmeldung"])
        elif not answer.strip():
            grade = dict(unanswered)
        elif task.get("zahl"):
            grade = grading.number_grade(task, answer)
        else:
            grade = dict(next(rated))
        if task.get("loesungsquelle"):
            grade["loesungsquelle"] = task["loesungsquelle"]
        if "punkte" in task:
            factor = {"richtig": 1, "teilweise": 0.5}.get(grade["urteil"], 0)
            grade.update(punkte=task["punkte"] * factor, max_punkte=task["punkte"])
        grades.append(grade)
    return grades


def _with_case(task: dict) -> str:
    return f"{grading.case_text(task['gruppe'])}\n\n{task['frage']}" if task.get("gruppe") else task["frage"]


def rename_course(data_dir: Path, old: str, new: str) -> None:
    events = data_dir / learning.FILE
    if events.exists():
        with core.locked(events):
            history = core.load_json(events, {})
            if old in history:
                history.setdefault(new, {}).update(history.pop(old))
                core.save_json(events, history)
    file = data_dir / FILE_NAME
    if file.exists():
        with core.locked(file):
            courses = core.load_json(file, {})
            if old in courses:
                attempt = courses.pop(old)
                for task in attempt["aufgaben"]:
                    if task.get("pfad"):
                        task["pfad"] = core.moved_path(task["pfad"], old, new) or task["pfad"]
                    if source := task.get("loesungsquelle"):
                        source["pfad"] = core.moved_path(source["pfad"], old, new) or source["pfad"]
                for grade in [*(attempt.get("bewertung") or []), *attempt.get("sofortfeedback", {}).values()]:
                    if source := grade.get("loesungsquelle"):
                        source["pfad"] = core.moved_path(source["pfad"], old, new) or source["pfad"]
                courses[new] = attempt
                core.save_json(file, courses)
    history_file = data_dir / HISTORY_FILE
    if history_file.exists():
        with core.locked(history_file):
            history = core.load_json(history_file, {})
            if old in history:
                history[new] = history.pop(old)
                core.save_json(history_file, history)


def similar(data_dir, course, ident, index):
    import re

    attempt = current(data_dir, course)
    if not attempt or attempt["id"] != ident or not attempt["bewertung"] or not 0 <= index < len(attempt["aufgaben"]):
        raise ai.AIError("Bitte zuerst die Klausur auswerten")
    source = attempt["aufgaben"][index]
    topics = {t["thema_id"] for t in source.get("themen", [])}
    years = set(re.findall(r"20[0-9]{2}", _with_case(source) + " " + attempt.get("titel", "")))
    if not years:
        years = set(re.findall(r"20[0-9]{2}", source.get("klausur_id", "")))
    exams = core.load_json(data_dir / past_exams.FILE_NAME, {}).get(course, {})
    for exam in exams.values():
        other = set(re.findall(r"20[0-9]{2}", exam["titel"]))
        if not years or not other or years & other or not exam.get("pool") or exam["id"] == source.get("klausur_id"):
            continue
        for task in past_exams.questions(exam):
            shared = topics & {t["thema_id"] for t in task["themen"]}
            if shared and task.get("richtig"):
                title = f"{exam['titel']} · Themenvorschlag {sorted(shared)[0]}"
                return _start_attempt(data_dir, course, 0, [task], draft={"id": "alt:" + exam["id"], "titel": title},
                                      mode="sofort", previous_id=ident)
    raise ai.AIError("Keine belegte Aufgabe aus einem anderen Jahr mit gleichem Thema gefunden.")
