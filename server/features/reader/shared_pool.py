"""Gemeinsamer Aufgabenpool: einzelne, selbst erstellte Aufgaben mit anderen im Kurs teilen und üben.

Der Dienst (tools/pool/worker.mjs) kennt nur Kurscode und Aufgaben. Kurscode und Gerätekennung liegen im
Schlüsselbund, geladene Aufgaben in `APP_DIR/reader/aufgaben-geteilt.json` (Schlüssel: stabile Kurs-ID).
Vor dem Teilen wird jede Aufgabe mit den Kursunterlagen verglichen: Originale (Altklausuren, Folien) bleiben lokal.
Üben braucht kein Netz und bei Auswahlaufgaben keine KI.
"""

import json
import os
import random
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

import keyring
from pydantic import Field, ValidationError, model_validator

import ai
import core
import search_index
from features.reader import exam_layout, grading, importer, mock_exam, past_exams, task_pool

# Eigener Dienst (docs/aufgabenpool.md), ohne Schrägstrich am Ende. Leer = Tab verborgen.
URL = "https://studyhub-pool.juliuspiwaronas.workers.dev"
SERVICE = "StudyHubAufgabenpool"
FILE_NAME = "aufgaben-geteilt.json"
CODE = re.compile(r"[0-9A-HJKMNP-TV-Z]{12}")
MAX_BYTES = 8_000_000
MAX_PAGES = 30  # Abrufe je Aktualisierung; der Dienst liefert 200 Aufgaben je Abruf
MAX_SHARE = 40
AUTO_INTERVAL = 60  # Sekunden zwischen zwei Prüfungen auf neue eigene Aufgaben
AUTO_PAUSE = 900  # nach einem Fehler (offline, Tagesgrenze) so lange warten
ORIGINAL_COVER = 0.7  # ab diesem Anteil auf einer Seite gilt eine Aufgabe als abgeschrieben
MIN_QUESTION = 30  # kürzere Fragen („Was ist der Barwert?“) nur zusammen mit den Optionen vergleichen
SOURCES = (".pdf", ".pptx", ".docx")
Reason = Literal["falsch", "original", "unpassend"]


class SharedTask(exam_layout.Format):
    """Paketformat 1. Fälle mit Unterfragen bekommen eine eigene Formatnummer; unbekannte werden übersprungen."""

    typ: Literal["einfachwahl", "mehrfachwahl", "freitext"]
    frage: Annotated[str, Field(min_length=1, max_length=5000)]
    optionen: list[exam_layout.ShortText] = Field(default_factory=list, max_length=10)
    richtig: list[int] = Field(default_factory=list, max_length=10)
    loesung: Annotated[str, Field(min_length=1, max_length=3000)]
    thema: Annotated[str, Field(max_length=80)] = ""
    herkunft: Literal["ki", "eigene"] = "ki"

    @model_validator(mode="after")
    def check(self):
        n = len(self.optionen)
        key_ok = len(set(self.richtig)) == len(self.richtig) and all(0 <= i < n for i in self.richtig)
        kind_ok = task_pool.kind(self.optionen, self.richtig) == self.typ
        if n == 1 or len(set(self.optionen)) != n or not key_ok or not kind_ok:
            raise ValueError("Format, Optionen und Schlüssel passen nicht zusammen")
        return self


FORMATS = {1: SharedTask}


# --- Zugang und Verbindung -----------------------------------------------------------------


def address() -> str:
    return (os.environ.get("STUDYHUB_POOL_URL") or URL).rstrip("/")


def _access(course_id: str) -> dict | None:
    raw = keyring.get_password(SERVICE, course_id)
    return json.loads(raw) if raw else None


def _require(course_id: str) -> dict:
    access = _access(course_id)
    if not access:
        raise ai.AIError("Dieser Kurs ist noch mit keinem Aufgabenpool verbunden")
    return access


def _call(method: str, path: str, access: dict | None = None, body: dict | None = None) -> dict:
    base = address()
    if not base:
        raise ai.AIError("Der gemeinsame Aufgabenpool ist noch nicht freigeschaltet")
    headers = {"Content-Type": "application/json", "User-Agent": "StudyHub-Mac/1.2"}
    if access:
        headers.update({"Authorization": f"Bearer {access['code']}", "X-Geraet": access["geraet"]})
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, data, headers, method=method),
                                    timeout=20) as response:
            raw = response.read(MAX_BYTES + 1)
        result = json.loads(raw) if len(raw) <= MAX_BYTES else None
        if not isinstance(result, dict):
            raise ValueError("Antwort")
        return result
    except urllib.error.HTTPError as error:
        try:
            message = str(json.loads(error.read(2000))["fehler"])[:200]
        except (ValueError, KeyError, TypeError, OSError):
            message = f"Der Aufgabenpool meldet Fehler {error.code}"
        raise ai.AIError(message) from None
    except (OSError, ValueError):
        raise ai.AIError("Der Aufgabenpool ist gerade nicht erreichbar. Geladene Aufgaben kannst du weiter "
                         "üben.") from None


def connect(data_dir: Path, course: str, code: str | None = None, automatic: bool = False) -> None:
    """Pool anlegen (ohne Code) oder mit dem Kurscode beitreten, auf Wunsch mit automatischem Teilen."""
    course_id = task_pool.course_id(data_dir, course)
    if _access(course_id):
        raise ai.AIError("Dieser Kurs ist schon mit einem Aufgabenpool verbunden")
    if code is None:
        clean = str(_call("POST", "/v1/pools", body={}).get("code"))
    else:  # abgetippte Codes: O/0 und I/L/1 werden wie im Alphabet des Dienstes gelesen
        clean = re.sub(r"[\s-]", "", code).upper().translate(str.maketrans("OIL", "011"))
    if not CODE.fullmatch(clean):
        raise ai.AIError("Der Kurscode besteht aus zwölf Zeichen, zum Beispiel ABCD-EFGH-1234")
    access = {"code": clean, "geraet": secrets.token_hex(16)}
    tasks = _load(access)  # prüft den Code, bevor er gespeichert wird
    keyring.set_password(SERVICE, course_id, json.dumps(access))
    _store(data_dir, course_id, *tasks)
    set_automatic(data_dir, course, automatic)


def disconnect(data_dir: Path, course: str) -> None:
    """Verbindung lösen. Beigetragene Aufgaben bleiben im Pool; vorher lassen sie sich einzeln entfernen."""
    course_id = task_pool.course_id(data_dir, course)
    if _access(course_id):
        keyring.delete_password(SERVICE, course_id)
    with core.locked(data_dir / FILE_NAME):
        courses = core.load_json(data_dir / FILE_NAME, {})
        if courses.pop(course_id, None) is not None:
            core.save_json(data_dir / FILE_NAME, courses)


def invite_code(data_dir: Path, course: str) -> str:
    code = _require(task_pool.course_id(data_dir, course))["code"]
    return "-".join(code[i:i + 4] for i in range(0, 12, 4))


# --- Laden ---------------------------------------------------------------------------------


def _load(access: dict) -> tuple[list[dict], int]:
    """Alle Aufgaben des Pools. Fremde Daten: Kennung und Inhalt werden einzeln geprüft, Ungültiges fällt weg."""
    tasks, skipped, after = {}, 0, ""
    for _ in range(MAX_PAGES):
        page = _call("GET", f"/v1/aufgaben?nach={after}", access)
        for item in page.get("aufgaben") or []:
            try:
                model = FORMATS.get(item["format"])
                if not re.fullmatch("[0-9a-f]{32}", item["id"]) or model is None:
                    raise ValueError("Format")
                content = model.model_validate(item["inhalt"]).model_dump()
                tasks[item["id"]] = {"id": item["id"], "format": item["format"], "eigene": bool(item.get("eigene")),
                                     **content}
            except (ValidationError, ValueError, KeyError, TypeError):
                skipped += 1
        after = page.get("weiter")
        if not isinstance(after, str) or not re.fullmatch("[0-9a-f]{32}", after):
            break
    return list(tasks.values()), skipped


def _store(data_dir: Path, course_id: str, tasks: list[dict], skipped: int) -> None:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        entry = courses.setdefault(course_id, {"geuebt": []})
        entry.update(aufgaben=tasks, uebersprungen=skipped, stand=time.time())
        core.save_json(file, courses)


def refresh(data_dir: Path, course: str) -> None:
    course_id = task_pool.course_id(data_dir, course)
    _store(data_dir, course_id, *_load(_require(course_id)))


def _entry(data_dir: Path, course_id: str) -> dict:
    return core.load_json(data_dir / FILE_NAME, {}).get(course_id, {"aufgaben": [], "geuebt": []})


def overview(data_dir: Path, course: str) -> dict:
    """Anzeige ohne Netz und ohne Lösungen."""
    course_id = task_pool.course_id(data_dir, course)
    connected = _access(course_id) is not None
    entry = _entry(data_dir, course_id) if connected else {"aufgaben": [], "geuebt": []}
    done = set(entry["geuebt"])
    return {
        "bereit": bool(address()), "verbunden": connected, "stand": entry.get("stand"),
        "uebersprungen": entry.get("uebersprungen", 0), "automatisch": bool(entry.get("automatisch")),
        "aufgaben": [{"id": t["id"], "frage": t["frage"], "typ": t["typ"], "thema": t["thema"],
                      "herkunft": t["herkunft"], "eigene": t["eigene"], "geuebt": t["id"] in done}
                     for t in entry["aufgaben"]],
        "teilbar": [{k: t[k] for k in ("id", "titel", "frage", "typ", "thema")}
                    for t in candidates(data_dir, course, entry["aufgaben"])] if connected else [],
    }


# --- Teilen --------------------------------------------------------------------------------


def _key(question: str, options: list[str]) -> str:
    """Gleiche Aufgabe trotz anderer Schreibweise oder Reihenfolge der Optionen."""
    def plain(text):
        return " ".join(text.split()).casefold()

    return sha256(json.dumps([plain(question), sorted(map(plain, options))]).encode()).hexdigest()[:16]


def candidates(data_dir: Path, course: str, shared: list[dict]) -> list[dict]:
    """Eigene Entwürfe und KI-Übungen aus Folien, die noch nicht im Pool sind. Importierte Altklausuren nie."""
    known = {_key(t["frage"], t["optionen"]) for t in shared}
    rows = [(draft["titel"], task, next(iter(task.get("themen") or []), ""))
            for draft in exam_layout.drafts(exam_layout.get(data_dir, course))
            for task in draft["aufgaben"]]
    for exam in core.load_json(data_dir / past_exams.FILE_NAME, {}).get(course, {}).values():
        if exam.get("art") == "entwurf":
            for task in exam["aufgaben"]:
                if solution := task["loesung"]:
                    topic = next((t["thema_id"] for t in task.get("themen") or []), "")
                    rows.append((exam["titel"], {**task, "richtig": solution["richtig"],
                                                 "loesung": solution["loesungsweg"]}, topic))
    result = []
    for title, task, topic in rows:
        if task.get("gruppe") or task.get("gruppe_id"):
            continue  # Unterfragen gehören zu ihrem Fall und lassen sich einzeln nicht lösen
        options, right, solution = task.get("optionen") or [], task.get("richtig") or [], task["loesung"]
        if task.get("zahl"):  # Format 1 kennt keinen Zahlenschlüssel, das Ergebnis steht deshalb in der Lösung
            solution = grading.number_solution(task)
        key = _key(task["frage"], options)
        if key in known:
            continue
        try:
            content = SharedTask(typ=task_pool.kind(options, right), frage=task["frage"], optionen=options,
                                 richtig=right, loesung=solution, thema=topic[:80])
        except ValidationError:
            continue
        known.add(key)
        result.append({"id": key, "titel": title, **content.model_dump()})
    return result


def _pages(course: str, files: list[Path]) -> list[tuple[str, int, set[str]]]:
    """Text aller lesbaren Kursunterlagen je Seite (Suchindex, neue Dateien werden vorher aufgenommen)."""
    listed = [(p, core.nfc(p.relative_to(core.MIRROR_DIR).as_posix())) for p in files
              if p.suffix.lower() in SOURCES]
    own = [(p, relative) for p, relative in listed if relative.split("/", 1)[0] == course]
    search_index.index_all(own)
    current = {relative for _, relative in own}
    with closing(search_index.connect()) as db:
        rows = db.execute("SELECT path, page, text FROM pages WHERE course = ?", (course,)).fetchall()
    return [(r["path"], r["page"], importer.grams(r["text"])) for r in rows if r["path"] in current]


def find_original(task: dict, pages: list[tuple[str, int, set[str]]]) -> dict | None:
    """Seite, von der die Aufgabe weitgehend wörtlich stammt. Umformulierungen und Scans erkennt das nicht."""
    texts = [" ".join([task["frage"], *task["optionen"]])]
    if task["optionen"] and len(importer.norm(task["frage"])) >= MIN_QUESTION:
        texts.append(task["frage"])
    own = [grams for grams in map(importer.grams, texts) if grams]
    for path, page, source in pages:
        if any(len(grams & source) / len(grams) >= ORIGINAL_COVER for grams in own):
            return {"pfad": path, "seite": page}
    return None


def share(data_dir: Path, course: str, ids: list[str], topic: str, files: list[Path]) -> dict:
    """Prüft die gewählten Aufgaben gegen die Unterlagen und schickt nur die eigenständigen an den Pool."""
    course_id = task_pool.course_id(data_dir, course)
    access = _require(course_id)
    chosen = [t for t in candidates(data_dir, course, _entry(data_dir, course_id)["aufgaben"]) if t["id"] in set(ids)]
    if not chosen:
        raise ai.AIError("Wähle mindestens eine Aufgabe aus, die noch nicht im Pool ist")
    if len(chosen) > MAX_SHARE:
        raise ai.AIError(f"Bitte höchstens {MAX_SHARE} Aufgaben auf einmal teilen")
    pages = _pages(course, files)
    if not pages:
        raise ai.AIError("Ohne lesbare Kursunterlagen kann StudyHub nicht prüfen, ob die Aufgaben eigenständig sind")
    rejected, tasks = [], []
    for task in chosen:
        if source := find_original(task, pages):
            rejected.append({"frage": task["frage"], **source})
        else:
            content = {k: task[k] for k in SharedTask.model_fields}
            content["thema"] = content["thema"] or topic.strip()[:80]
            tasks.append({"format": 1, "inhalt": content})
    result = {"neu": 0, "doppelt": 0}
    if tasks:
        answer = _call("POST", "/v1/aufgaben", access, {"aufgaben": tasks})
        result = {k: int(answer.get(k) or 0) for k in result}
        try:
            refresh(data_dir, course)
        except ai.AIError as error:  # geteilt ist geteilt; die Liste kommt beim nächsten Aktualisieren
            core.log(f"Aufgabenpool: {error}")
    return {**result, "abgelehnt": rejected}


# --- Automatisch teilen --------------------------------------------------------------------


def set_automatic(data_dir: Path, course: str, on: bool) -> None:
    """Schalter je Kurs. Beim Einschalten gelten alle vorhandenen Aufgaben als bekannt: Nur neue werden geteilt."""
    course_id = task_pool.course_id(data_dir, course)
    _require(course_id)
    present = [t["id"] for t in candidates(data_dir, course, [])] if on else []
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        entry = courses.setdefault(course_id, {"aufgaben": [], "geuebt": []})
        if on and not entry.get("automatisch"):
            entry["bekannt"] = sorted({*entry.get("bekannt", []), *present})
        entry["automatisch"] = on
        core.save_json(file, courses)


def share_new(data_dir: Path, course: str, files: Callable[[], list[Path]]) -> int:
    """Teilt eigene Aufgaben, die seit dem Einschalten dazugekommen sind, höchstens MAX_SHARE je Aufruf.
    Jede wird nur einmal versucht: Zurückgehaltene und später entfernte kommen nicht von selbst wieder."""
    course_id = task_pool.course_id(data_dir, course)
    entry = _entry(data_dir, course_id)
    if not entry.get("automatisch"):
        return 0
    known = set(entry.get("bekannt", []))
    ids = [t["id"] for t in candidates(data_dir, course, entry["aufgaben"]) if t["id"] not in known][:MAX_SHARE]
    if not ids:
        return 0
    result = share(data_dir, course, ids, "", files())
    _remember(data_dir, course_id, ids)
    return result["neu"]


def _remember(data_dir: Path, course_id: str, ids: list[str]) -> None:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        if entry := courses.get(course_id):
            entry["bekannt"] = sorted({*entry.get("bekannt", []), *ids})
            core.save_json(file, courses)


def watch(data_dir: Path, stopping: threading.Event, log: Callable[[str], None],
          files: Callable[[], list[Path]]) -> None:
    """Hintergrundarbeit des Bausteins: neue eigene Aufgaben verbundener Kurse teilen, solange die App läuft."""
    paused: dict[str, float] = {}
    while not stopping.wait(AUTO_INTERVAL):
        share_all(data_dir, log, files, paused)


def share_all(data_dir: Path, log: Callable[[str], None], files: Callable[[], list[Path]],
              paused: dict[str, float]) -> None:
    if not address():
        return
    active = {key for key, entry in core.load_json(data_dir / FILE_NAME, {}).items() if entry.get("automatisch")}
    for course, course_id in core.load_json(data_dir / "aufgabenkurse.json", {}).items():
        if course_id not in active or time.monotonic() < paused.get(course_id, 0):
            continue
        try:
            if count := share_new(data_dir, course, files):
                log(f"Aufgabenpool: {count} neue Aufgaben automatisch geteilt")
        except Exception as error:  # ein Kurs darf die anderen und den Thread nicht aufhalten
            paused[course_id] = time.monotonic() + AUTO_PAUSE
            log(f"Aufgabenpool: automatisches Teilen später erneut ({error})")


# --- Entfernen und melden ------------------------------------------------------------------


def _forget(data_dir: Path, course_id: str, task_id: str) -> None:
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        if entry := courses.get(course_id):
            gone = {_key(t["frage"], t["optionen"]) for t in entry["aufgaben"] if t["id"] == task_id}
            entry["bekannt"] = sorted({*entry.get("bekannt", []), *gone})  # Entferntes nicht von selbst neu teilen
            entry["aufgaben"] = [t for t in entry["aufgaben"] if t["id"] != task_id]
            core.save_json(file, courses)


def remove(data_dir: Path, course: str, task_id: str) -> None:
    course_id = task_pool.course_id(data_dir, course)
    _call("DELETE", f"/v1/aufgaben/{task_id}", _require(course_id))
    _forget(data_dir, course_id, task_id)


def report(data_dir: Path, course: str, task_id: str, reason: Reason) -> None:
    """Blendet die Aufgabe hier sofort aus, nach der zweiten Meldung für alle."""
    course_id = task_pool.course_id(data_dir, course)
    _call("POST", f"/v1/aufgaben/{task_id}/meldung", _require(course_id), {"grund": reason})
    _forget(data_dir, course_id, task_id)


# --- Üben ----------------------------------------------------------------------------------


def start(data_dir: Path, course: str, count: int, topic: str = "") -> dict:
    """Neue Übung aus dem Pool: noch nicht geübte Aufgaben zuerst, ohne KI zusammengestellt."""
    course_id = task_pool.course_id(data_dir, course)
    entry = _entry(data_dir, course_id)
    rows = [t for t in entry["aufgaben"] if not topic or t["thema"] == topic]
    if not rows:
        raise ai.AIError("Dazu gibt es im Pool noch keine Aufgaben")
    done = set(entry["geuebt"])
    random.shuffle(rows)
    chosen = sorted(rows, key=lambda t: t["id"] in done)[:count]
    tasks = [{"frage": t["frage"], "optionen": t["optionen"], "richtig": t["richtig"], "loesung": t["loesung"],
              "geteilt": True, "quelle": "Aufgabenpool, Lösung ungeprüft", "kurs_id": course_id, "klausur_id": "pool",
              "aufgabe_id": f"pool:{t['id']}", "revision": 1,
              "themen": [{"thema_id": t["thema"], "von": "quelle", "status": "vorschlag"}] if t["thema"] else []}
             for t in chosen]
    attempt = mock_exam.start_tasks(data_dir, course, tasks, "Aus dem Aufgabenpool")
    file = data_dir / FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        if course_id in courses:
            seen = courses[course_id]["geuebt"]
            seen.extend(t["id"] for t in chosen if t["id"] not in seen)
            core.save_json(file, courses)
    return attempt
