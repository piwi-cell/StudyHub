"""Gemeinsamer Lernstand je Kurs und Thema: App und Claude schreiben und lesen dieselben Daten.

Zwei Quellen, bewusst getrennt:
- belegt: bewertete Antworten (Probeklausur, Lerneinheit, „Teste mich“, save_study_result). Sie liegen wie bisher in
  `lernereignisse.json` (learning.py), damit Radar, „Heute lernen“ und Wiederholungstermine sie ohne Umbau sehen.
- vermutet: normale Fragen, die Claude meldet (record_study_question), in `lernstand.json`. Sie sagen nur, wo jemand
  nachgefragt hat, nicht, was er kann.
Das Thema einer Meldung ist gegeben (Claude), aus dem Fragetext vermutet oder offen; vermutete Zuordnungen sind als
solche markiert und lassen sich korrigieren. Themen-IDs sind dieselben wie im Aufgabenpool (eine Liste je Kurs).
"""
import re
import unicodedata
from pathlib import Path
from time import time
from uuid import uuid4

import core
from features.reader import importer, learning

FILE = "lernstand.json"
MAX_HINTS = 200  # je Kurs; die ältesten fallen heraus
MAX_NEW_TOPICS = 30  # neue Themen pro Kurs, die nur aus Meldungen entstehen
UNASSIGNED = "ohne Zuordnung"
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


def record_results(folder: Path, course: str, items: list[dict]) -> None:
    """Bewertete Antworten außerhalb der Probeklausur: items [{frage, urteil, thema?, quelle?}] → belegt."""
    if not items:
        return
    path = folder / learning.FILE
    rows = []
    batch = []  # Themen aus dieser Meldung gelten schon für die folgenden Aufgaben derselben Meldung
    for item in items:
        topic, how = resolve(folder, course, item.get("thema"), str(item.get("frage") or ""), batch)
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


def record_question(folder: Path, course: str, question: str, topic: str = "", difficulty: str = "",
                    path: str = "", page: int | None = None) -> dict:
    """Eine normale Frage aus dem Chat: Hinweis (vermutet), kein Beleg für Können oder Nichtkönnen."""
    thema, how = resolve(folder, course, topic, f"{question} {difficulty}")
    hint = {"id": uuid4().hex[:12], "zeit": time(), "frage": str(question)[:300], "thema": thema, "zuordnung": how,
            "schwierigkeit": str(difficulty)[:300], "pfad": path[:300], "seite": page}
    file = folder / FILE
    with core.locked(file):
        data = core.load_json(file, {})
        hints = data.setdefault(course, {}).setdefault("hinweise", [])
        hints.append(hint)
        del hints[:-MAX_HINTS]
        core.save_json(file, data)
    return hint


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
            row["einschaetzung"] = "nur gefragt"
        else:
            row["einschaetzung"] = "offen"
    return rows


def state(folder: Path, course: str) -> dict:
    rows = [r for r in _topic_rows(folder, course).values()
            if r["id"] != UNASSIGNED or r["fragen"] or any(r["belegt"].values())]
    order = {"Schwierigkeiten": 0, "gemischt": 1, "erst ein Ergebnis": 2, "nur gefragt": 3, "sicher": 4, "offen": 5}
    rows.sort(key=lambda r: (order[r["einschaetzung"]], r["id"] == UNASSIGNED, r["name"]))
    events = core.load_json(folder / learning.FILE, {}).get(course, {})
    check = [{"id": f"ereignis:{k}", "art": "Antwort", "text": e.get("frage") or "", "thema": (e["themen"] or [""])[0],
              "zeit": e["zeit"]} for k, e in events.items() if e.get("zuordnung") == "vermutet"]
    check += [{"id": f"frage:{h['id']}", "art": "Frage", "text": h["frage"], "thema": h["thema"], "zeit": h["zeit"]}
              for h in _hints(folder, course) if h["zuordnung"] == "vermutet"]
    check.sort(key=lambda c: -c["zeit"])
    result = {"kurs": course, "themen": rows, "zuordnen": check[:15],
              "alle_themen": [t for t in known_topics(folder, course)]}
    result["markdown"] = markdown(result, _hints(folder, course))
    return result


def markdown(data: dict, hints: list[dict]) -> str:
    """Kurzfassung für Claude und Mensch. „belegt“ = bewertete Antworten, „gefragt“ = nur Hinweis."""
    lines = [f"# Lernstand {data['kurs']}", "",
             "Belegt = bewertete Antworten. Gefragt = Fragen im Chat, kein Beleg für Können. "
             "„(Zuordnung vermutet)“ = Thema aus dem Text abgeleitet."]
    for row in data["themen"]:
        b = row["belegt"]
        parts = []
        if any(b.values()):
            parts.append("belegt: " + ", ".join(f"{b[v]}× {v}" for v in VERDICTS if b[v]))
        if row["geraten"]:
            parts.append(f"{row['geraten']}× geraten")
        if row["fragen"]:
            parts.append(f"gefragt: {row['fragen']}×")
        flag = " (Zuordnung teils vermutet)" if row["vermutet"] else ""
        detail = f" ({'; '.join(parts)})" if parts else ""
        lines.append(f"- **{row['name']}** – {row['einschaetzung']}{detail}{flag}")
        for hint in [h for h in hints if (h["thema"] or UNASSIGNED) == row["id"] and h["schwierigkeit"]][-2:]:
            lines.append(f"  - Schwierigkeit laut Chat: {hint['schwierigkeit']} (Frage: {hint['frage'][:100]})")
    if len(lines) == 3:
        lines.append("- Noch keine Daten.")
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


def rename_course(folder: Path, old: str, new: str) -> None:
    file = folder / FILE
    if file.exists():
        with core.locked(file):
            data = core.load_json(file, {})
            if old in data:
                data.setdefault(new, {}).setdefault("hinweise", []).extend(data.pop(old).get("hinweise", []))
                core.save_json(file, data)
