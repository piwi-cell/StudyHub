"""Gemeinsamer Lernstand je Kurs und Thema: App und Claude schreiben und lesen dieselben Daten.

Zwei Quellen, bewusst getrennt:
- belegt: bewertete Antworten (Probeklausur, Lerneinheit, „Teste mich“, save_study_result). Sie liegen wie bisher in
  `lernereignisse.json` (learning.py), damit Radar, „Heute lernen“ und Wiederholungstermine sie ohne Umbau sehen.
- nachgefragt: normale Fragen, die Claude meldet (record_study_question), in `lernstand.json`. Sie sagen nur, wo jemand
  nachgefragt hat, nicht, was er kann. Stark oder schwach folgt nur aus belegten Antworten. Zu einem nachgefragten
  Thema kann ein kurzes Auffrischen vorgeschlagen werden, aber nur, wenn Claude beim Eintragen „Wiederholung sinnvoll“
  einschätzt (keine feste Regel: eine lange, gründliche Klärung braucht es nicht). Startwerte der Abstände 1, 3, 7, 21
  Tage aus sessions.DAYS; eine erneute Nachfrage beginnt von vorn, „Kann ich schon“ oder eine richtige Antwort rückt
  vor, „Nicht nötig“ streicht den Vorschlag. Höchstens DAILY_LIMIT Themen auf einmal.
Das Thema einer Meldung ist gegeben (Claude), aus dem Fragetext vermutet oder offen; vermutete Zuordnungen sind als
solche markiert und lassen sich korrigieren. Themen-IDs sind dieselben wie im Aufgabenpool (eine Liste je Kurs).
"""
import re
import unicodedata
from pathlib import Path
from time import time
from uuid import uuid4

import core
import lernfragen
from features.reader import importer, learning, sessions

FILE = "lernstand.json"
MAX_HINTS = 200  # je Kurs; die ältesten fallen heraus
MAX_NEW_TOPICS = 30  # neue Themen pro Kurs, die nur aus Meldungen entstehen
UNASSIGNED = "ohne Zuordnung"
REPEAT = ("sinnvoll", "nicht_noetig")  # Einschätzung von Claude beim Eintragen einer Frage
DAILY_LIMIT = 3  # höchstens so viele Themen zum Auffrischen auf einmal
VERDICTS = ("richtig", "teilweise", "falsch", "offen")


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text.casefold()))


def _label(text: object) -> str:
    return " ".join(str(text or "").split())[:80].strip(" .")


def _hints(folder: Path, course: str) -> list[dict]:
    return core.load_json(folder / FILE, {}).get(course, {}).get("hinweise", [])


def known_topics(folder: Path, course: str) -> list[str]:
    """Eine Themenliste je Kurs: Pool (Altklausuren, PDF-Einstieg), bewertete Ereignisse und gemeldete Fragen."""
    topics = list(importer.known_topics(folder, course))
    events = core.load_json(folder / learning.FILE, {}).get(course, {}).values()
    extra = [t for e in events for t in e["themen"]] + [h["thema"] for h in _hints(folder, course) if h["thema"]]
    seen = {norm(t) for t in topics}
    for topic in extra:
        if norm(topic) not in seen:
            seen.add(norm(topic))
            topics.append(topic)
    return topics


def resolve(folder: Path, course: str, topic: object = "", context: str = "",
            extra: list[str] | None = None) -> tuple[str, str]:
    """(Thema, Zuordnung). Zuordnung: „gegeben“ (genanntes Thema), „vermutet“ (aus dem Text abgeleitet) oder „offen“."""
    known = {norm(t): t for t in [*known_topics(folder, course), *(extra or [])]}
    label = _label(topic)
    if label and len(norm(label)) >= 3:
        if norm(label) in known:
            return known[norm(label)], "gegeben"
        new = [t for t in known.values() if t not in importer.known_topics(folder, course)]
        return (label, "gegeben") if len(new) < MAX_NEW_TOPICS else ("", "offen")
    haystack = norm(context)
    found = [name for key, name in known.items() if len(key) >= 5 and key in haystack]
    return (found[0], "vermutet") if len(found) == 1 else ("", "offen")


def _recall(data: dict, course: str) -> dict:
    return data.setdefault(course, {}).setdefault("auffrischen", {})


def _advance(recall: dict, topic: str, good: bool) -> None:
    """Auffrischen nach einem Ergebnis: gekonnt rückt die Abstände (1, 3, 7, 21 Tage) vor, sonst wieder 1 Tag."""
    entry = recall.get(topic)
    if not entry:
        return
    stage = entry["stufe"] + 1 if good else 0
    if stage >= len(sessions.DAYS):
        del recall[topic]
        return
    entry.update(stufe=stage, faellig=time() + sessions.DAYS[stage] * 86400)


def mark_known(folder: Path, course: str, topic: str, discard: bool = False) -> dict:
    """„Kann ich schon“: das Auffrischen rückt eine Stufe weiter; discard („nicht nötig“) streicht den Vorschlag.
    Beides ist kein Ergebnis und keine Bewertung."""
    file = folder / FILE
    with core.locked(file):
        data = core.load_json(file, {})
        if topic not in _recall(data, course):
            raise KeyError(topic)
        if discard:
            del data[course]["auffrischen"][topic]
        else:
            _advance(data[course]["auffrischen"], topic, True)
        core.save_json(file, data)
    return {"ok": True}


def record_results(folder: Path, course: str, items: list[dict]) -> None:
    """Bewertete Antworten außerhalb der Probeklausur: items [{frage, urteil, thema?, quelle?}] → belegt."""
    if not items:
        return
    path = folder / learning.FILE
    rows = []
    batch = []  # Themen aus dieser Meldung gelten schon für die folgenden Aufgaben derselben Meldung
    for item in items:
        topic, how = resolve(folder, course, item.get("thema"), str(item.get("frage") or ""), batch)
        if item.get("vermutet") and topic:  # Thema von der KI bei der Bewertung: unter „Meine Fehler“ korrigierbar
            how = "vermutet"
        if topic and topic not in batch:
            batch.append(topic)
        rows.append({"zeit": time(), "aufgabe": None, "revision": None, "themen": [topic] if topic else [],
                     "urteil": item["urteil"], "geraten": False, "fehlerart": None, "zuordnung": how,
                     "frage": str(item.get("frage") or "")[:200],
                     "herkunft": item.get("herkunft", "claude")})
    with core.locked(path):
        data = core.load_json(path, {})
        events = data.setdefault(course, {})
        for row in rows:
            events[f"ext-{uuid4().hex[:12]}"] = row
        core.save_json(path, data)
    graded = [(r["themen"][0], r["urteil"]) for r in rows if r["themen"] and r["urteil"] != "offen"]
    if graded:  # eine bewertete Antwort zählt als Auffrischen des Themas
        file = folder / FILE
        with core.locked(file):
            state_data = core.load_json(file, {})
            for topic, verdict in graded:
                _advance(_recall(state_data, course), topic, verdict == "richtig")
            core.save_json(file, state_data)


def record_question(folder: Path, course: str, question: str, topic: str = "", difficulty: str = "",
                    path: str = "", page: int | None = None, repeat: str = "", reason: str = "",
                    guessed: bool = False) -> dict:
    """Eine normale Frage aus dem Chat: Hinweis (vermutet), kein Beleg für Können oder Nichtkönnen."""
    thema, how = resolve(folder, course, topic, f"{question} {difficulty}")
    if guessed and thema:  # Thema von der KI nebenbei gewählt: prüfbar unter „vermutete Zuordnungen“
        how = "vermutet"
    hint = {"id": uuid4().hex[:12], "zeit": time(), "frage": str(question)[:300], "thema": thema, "zuordnung": how,
            "schwierigkeit": str(difficulty)[:300], "pfad": path[:300], "seite": page,
            "wiederholung": repeat if repeat in REPEAT else "", "grund": str(reason)[:200]}
    file = folder / FILE
    with core.locked(file):
        data = core.load_json(file, {})
        hints = data.setdefault(course, {}).setdefault("hinweise", [])
        hints.append(hint)
        del hints[:-MAX_HINTS]
        recall = _recall(data, course)
        # Nur ein Vorschlag von Claude („sinnvoll“) oder eine erneute Nachfrage zu einem schon vorgemerkten Thema
        # macht das Thema zum Auffrischen fällig; keine feste Regel. Die Abstände beginnen dann von vorn.
        if thema and (hint["wiederholung"] == "sinnvoll" or thema in recall):
            recall[thema] = {"stufe": 0, "faellig": time() + sessions.DAYS[0] * 86400, "frage": hint["frage"],
                             "grund": hint["grund"] or recall.get(thema, {}).get("grund", "")}
        core.save_json(file, data)
    return hint


def forget_question(folder: Path, course: str, ident: str) -> None:
    """Eintrag einer Frage zurücknehmen (im Tab „Fragen“ gelöscht oder neu gestellt). Schlägt keine der übrigen Fragen
    zum Thema ein Auffrischen vor, entfällt auch der Vorschlag (außer es wurde schon damit geübt)."""
    file = folder / FILE
    with core.locked(file):
        data = core.load_json(file, {})
        hints = data.get(course, {}).get("hinweise", [])
        gone = next((h for h in hints if h["id"] == ident), None)
        if not gone:
            return
        hints.remove(gone)
        recall = _recall(data, course)
        entry = recall.get(gone["thema"])
        if entry and entry["stufe"] == 0:
            left = [h for h in hints if h["thema"] == gone["thema"] and h["wiederholung"] == "sinnvoll"]
            if not left:
                del recall[gone["thema"]]
            elif entry["frage"] == gone["frage"]:
                entry["frage"] = left[-1]["frage"]
        core.save_json(file, data)


def _topic_rows(folder: Path, course: str) -> dict:
    stats = learning.summary(folder, course)["themen"]
    rows = {}
    for topic in known_topics(folder, course) + [UNASSIGNED]:
        s = stats.get(topic)
        rows[topic] = {"id": topic, "name": topic,
                       "belegt": {v: (s["urteile"].get(v, 0) if s else 0) for v in VERDICTS},
                       "geraten": s["geraten"] if s else 0, "vermutet": s["vermutet"] if s else 0, "fragen": 0,
                       "zuletzt_gefragt": None}
    for hint in _hints(folder, course):
        row = rows[hint["thema"] if hint["thema"] in rows else UNASSIGNED]
        row["fragen"] += 1
        row["zuletzt_gefragt"] = max(row["zuletzt_gefragt"] or 0, hint["zeit"])
    for row in rows.values():
        b = row["belegt"]
        wrong = b["falsch"] + b["teilweise"]
        n = wrong + b["richtig"]
        if n >= 2 and wrong > b["richtig"]:
            row["einschaetzung"] = "Schwierigkeiten"
        elif n >= 3 and b["richtig"] >= 2 * wrong and not row["geraten"]:
            row["einschaetzung"] = "sicher"
        elif n == 1:
            row["einschaetzung"] = "erst ein Ergebnis"
        elif n:
            row["einschaetzung"] = "gemischt"
        elif row["fragen"]:
            row["einschaetzung"] = "neu nachgefragt"
        else:
            row["einschaetzung"] = "offen"
    return rows


OVERVIEW_TOPICS = 20


def overview(folder: Path, course: str) -> str:
    """Knapp für die Chats: nur Themen mit Daten, Schwierigkeiten zuerst, dazu was zuletzt unklar war."""
    order = {"Schwierigkeiten": 0, "gemischt": 1, "erst ein Ergebnis": 2, "neu nachgefragt": 3, "sicher": 4}
    rows = [r for r in _topic_rows(folder, course).values()
            if r["id"] != UNASSIGNED and (r["fragen"] or any(r["belegt"].values()))]
    rows.sort(key=lambda r: (order.get(r["einschaetzung"], 9), r["name"]))
    unclear = {h["thema"]: h["schwierigkeit"] for h in _hints(folder, course) if h["schwierigkeit"]}
    lines = []
    for row in rows[:OVERVIEW_TOPICS]:
        parts = [f"{row['belegt'][v]}× {v}" for v in VERDICTS if row["belegt"][v]]
        if row["fragen"]:
            parts.append(f"{row['fragen']}× nachgefragt")
        note = f"; zuletzt unklar: {unclear[row['id']][:150]}" if row["id"] in unclear else ""
        lines.append(f"- {row['name']}: {row['einschaetzung']} ({', '.join(parts)}{note})")
    return "\n".join(lines)


def state(folder: Path, course: str) -> dict:
    rows = [r for r in _topic_rows(folder, course).values()
            if r["id"] != UNASSIGNED or r["fragen"] or any(r["belegt"].values())]
    order = {"Schwierigkeiten": 0, "gemischt": 1, "erst ein Ergebnis": 2, "neu nachgefragt": 3, "sicher": 4, "offen": 5}
    rows.sort(key=lambda r: (order[r["einschaetzung"]], r["id"] == UNASSIGNED, r["name"]))
    events = core.load_json(folder / learning.FILE, {}).get(course, {})
    check = [{"id": f"ereignis:{k}", "art": "Antwort", "text": e.get("frage") or "", "thema": (e["themen"] or [""])[0],
              "zeit": e["zeit"]} for k, e in events.items() if e.get("zuordnung") == "vermutet"]
    check += [{"id": f"frage:{h['id']}", "art": "Frage", "text": h["frage"], "thema": h["thema"], "zeit": h["zeit"]}
              for h in _hints(folder, course) if h["zuordnung"] == "vermutet"]
    check.sort(key=lambda c: -c["zeit"])
    due = sorted(({"thema": t, "frage": e["frage"], "grund": e.get("grund", ""), "stufe": e["stufe"],
                   "faellig": e["faellig"]}
                  for t, e in core.load_json(folder / FILE, {}).get(course, {}).get("auffrischen", {}).items()
                  if e["faellig"] <= time()), key=lambda e: e["faellig"])
    result = {"kurs": course, "themen": rows, "zuordnen": check[:15], "auffrischen": due[:DAILY_LIMIT],
              "alle_themen": [t for t in known_topics(folder, course)]}
    result["markdown"] = markdown(result, _hints(folder, course))
    return result


def markdown(data: dict, hints: list[dict]) -> str:
    """Kurzfassung für Claude und Mensch. „belegt“ = bewertete Antworten, „nachgefragt“ = nur Hinweis."""
    lines = [f"# Lernstand {data['kurs']}", "",
             "Belegt = bewertete Antworten. Nachgefragt = Fragen im Chat: Zeichen von Neugier, kein Beleg für "
             "Können oder Nichtkönnen. "
             "„(Zuordnung vermutet)“ = Thema aus dem Text abgeleitet."]
    for row in data["themen"]:
        b = row["belegt"]
        parts = []
        if any(b.values()):
            parts.append("belegt: " + ", ".join(f"{b[v]}× {v}" for v in VERDICTS if b[v]))
        if row["geraten"]:
            parts.append(f"{row['geraten']}× geraten")
        if row["fragen"]:
            parts.append(f"nachgefragt: {row['fragen']}×")
        flag = " (Zuordnung teils vermutet)" if row["vermutet"] else ""
        detail = f" ({'; '.join(parts)})" if parts else ""
        lines.append(f"- **{row['name']}** – {row['einschaetzung']}{detail}{flag}")
        for hint in [h for h in hints if (h["thema"] or UNASSIGNED) == row["id"] and h["schwierigkeit"]][-2:]:
            lines.append(f"  - Zuletzt nachgefragt, noch unklar: {hint['schwierigkeit']} "
                         f"(Frage: {hint['frage'][:100]})")
    if len(lines) == 3:
        lines.append("- Noch keine Daten.")
    if data["auffrischen"]:
        lines += ["", "Zum Auffrischen vorgeschlagen (freiwillig; kurze Selbsttest-Frage, erst die Antwort "
                      "zählt als Ergebnis):"]
        lines += [f"- {e['thema']} (nachgefragt: {e['frage'][:80]}){' – ' + e['grund'] if e['grund'] else ''}"
                  for e in data["auffrischen"]]
    return "\n".join(lines)


def correct(folder: Path, course: str, ident: str, topic: str) -> dict:
    """Zuordnung eines Eintrags ändern (ident aus state()["zuordnen"]); danach gilt sie als bestätigt."""
    topic = _label(topic)
    kind, _, key = ident.partition(":")
    if kind == "ereignis":
        file = folder / learning.FILE
        with core.locked(file):
            data = core.load_json(file, {})
            event = data.get(course, {}).get(key)
            if not event:
                raise KeyError(ident)
            event.update(themen=[topic] if topic else [], zuordnung="bestaetigt")
            core.save_json(file, data)
    elif kind == "frage":
        file = folder / FILE
        with core.locked(file):
            data = core.load_json(file, {})
            hint = next((h for h in data.get(course, {}).get("hinweise", []) if h["id"] == key), None)
            if not hint:
                raise KeyError(ident)
            hint.update(thema=topic, zuordnung="bestaetigt")
            core.save_json(file, data)
    else:
        raise KeyError(ident)
    return {"ok": True}


def courses(folder: Path) -> list[str]:
    names = set(core.load_json(folder / learning.FILE, {})) | set(core.load_json(folder / FILE, {}))
    return sorted(names)


def register() -> None:
    """Der Reader führt den Lernstand: Fragen aus dem Chat (Tab „Fragen“) landen hier als „nachgefragt“."""
    folder = core.APP_DIR / "reader"

    def record(course: str, question: str, topic: str, path: str, page: int | None, repeat: bool,
               unclear: str = "") -> str:
        return record_question(folder, course, question, topic, unclear, path=path, page=page,
                               repeat="sinnvoll" if repeat else "", guessed=True)["id"]

    lernfragen.register(lernfragen.Keeper(
        active=lambda: bool(core.load_config().get("features", {}).get("reader", {}).get("enabled")),
        topics=lambda course: known_topics(folder, course), record=record,
        forget=lambda course, ident: forget_question(folder, course, ident),
        overview=lambda course: overview(folder, course)))


def rename_course(folder: Path, old: str, new: str) -> None:
    file = folder / FILE
    if file.exists():
        with core.locked(file):
            data = core.load_json(file, {})
            if old in data:
                data.setdefault(new, {}).setdefault("hinweise", []).extend(data.pop(old).get("hinweise", []))
                core.save_json(file, data)
