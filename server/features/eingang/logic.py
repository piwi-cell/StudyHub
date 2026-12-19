"""Fachlogik des Eingangs: Warteschlange, Einordnen durch die KI, Ablegen und Rückgängig.

Speicher: <data_dir>/eingang.json ({"eintraege": [...]}), wartende Dateien unter <data_dir>/wartend/<id>/<name>.
Ein Eintrag: id, name, art ("datei" | "ordner"), status ("pruefe" | "wartend" | "abgelegt"), zeit, quelle (nur
Ordner aus dem nativen Dialog: absoluter Pfad, wird nicht kopiert), vorschlag ({kurs, kategorie, grund, sicher}),
ziel ({kurs, kategorie, pfad}), fehler.
Abgelegt wird über uploads.place (Datei) bzw. uploads.import_tree (Ordner/ZIP, Gliederung bleibt, nur der Kurs
wird bestimmt). Rückgängig gibt es für Einzeldateien: Sie wandern zurück in den Eingang.
"""

import shutil
import time
import uuid
import zipfile
from pathlib import Path

import ai
import core
import ki_kontext
import studyhub
import uploads

STORE_NAME = "eingang.json"
WAITING_DIR = "wartend"
CATEGORIES = uploads.CATEGORIES
GENERAL = uploads.GENERAL
BATCH = 8  # Dateien je KI-Anfrage
EXCERPT = 2500  # Zeichen Text je Datei (erste Seiten)
SAMPLES = 15  # Beispielpfade je Kurs als Hinweis für die KI
KEEP_DONE = 30  # so viele abgelegte Einträge bleiben für „Zuletzt einsortiert“ und Rückgängig
CHEAP_MODEL = {ai.CLAUDE_ABO: "claude-haiku-5-5", "claude": "claude-haiku-5-5"}  # Einordnen ist eine leichte Aufgabe
PROFILE_MARK = f"{uploads.FOLDER}/Lernstrategie"
WATCH_FOLDER = "Eingang"  # im Zielordner (Bibliothek): was hier landet, übernimmt die App in den Eingang
PARTIAL = {".crdownload", ".download", ".part", ".partial", ".tmp", ".opdownload"}  # Downloads im Gange
SETTLE = 2.0  # Sekunden ohne Änderung, bevor eine Datei aus dem Eingangsordner als fertig gilt

SYSTEM = (
    "Du sortierst Unterlagen von Studierenden der Universität Mannheim für die App StudyHub. Für jede Datei "
    "bekommst du Namen und Textanfang. Wähle den passenden Kurs aus der Liste; ist die Datei kursübergreifend "
    f"(z. B. Lernstrategie, Lerntechnik, Prüfungsorganisation, Angebote von Uni oder Initiativen), wähle „{GENERAL}“. "
    "Wähle die Kategorie: Skript (Vorlesungsfolien, Skript, Kapitel), Übung (Übungsblatt, Tutorium, Aufgaben), "
    "Altklausur (frühere Klausur, Probeklausur), Lösung (Musterlösung zu Übung oder Klausur), Lernstrategie "
    "(Lernmethoden, Lernplan, Tipps zum Lernen), Organisatorisches (Verwaltung und Prüfungsregeln: erlaubte "
    "Taschenrechner und Hilfsmittel, Anmeldung, Prüfungsordnung, Termine), Formelsammlung (Formeln, Spickzettel, "
    "Merkblatt), Sonstiges. "
    "sicher ist nur true, wenn Kurs und Kategorie eindeutig aus Name oder Text hervorgehen; im Zweifel false. "
    "grund: höchstens ein kurzer Satz auf Deutsch."
)


class InboxError(Exception):
    pass




def _locked(data_dir: Path):
    """Sperre für eingang.json (core.locked: auch gegen andere Prozesse, im selben Thread wiederholt betretbar)."""
    return core.locked(data_dir / STORE_NAME)


# --- Speicher ---------------------------------------------------------------------


def _load(data_dir: Path) -> list[dict]:
    return core.load_json(data_dir / STORE_NAME, {"eintraege": []})["eintraege"]


def _save(data_dir: Path, entries: list[dict]) -> None:
    done = [e for e in entries if e["status"] == "abgelegt"]
    drop = {e["id"] for e in sorted(done, key=lambda e: e["zeit"])[:-KEEP_DONE]} if len(done) > KEEP_DONE else set()
    data_dir.mkdir(parents=True, exist_ok=True)
    core.save_json(data_dir / STORE_NAME, {"eintraege": [e for e in entries if e["id"] not in drop]})


def entries(data_dir: Path) -> list[dict]:
    with _locked(data_dir):
        return _load(data_dir)


def _waiting_file(data_dir: Path, entry: dict) -> Path:
    return data_dir / WAITING_DIR / entry["id"] / entry["name"]


def _find(items: list[dict], entry_id: str) -> dict:
    for entry in items:
        if entry["id"] == entry_id:
            return entry
    raise InboxError("Eintrag nicht gefunden")


def _new(name: str, art: str, **extra) -> dict:
    return {"id": uuid.uuid4().hex[:12], "name": name, "art": art, "status": "pruefe", "zeit": time.time(),
            "vorschlag": None, "ziel": None, "fehler": "", **extra}


# --- Annehmen ---------------------------------------------------------------------


def add_file(data_dir: Path, filename: str, chunks) -> dict:
    """Datei in den Eingang legen (chunks: Bytes-Blöcke). ZIPs werden später als Ordner übernommen."""
    name = uploads.clean_name(filename)  # wirft UploadError bei unerlaubtem Typ
    entry = _new(name, "ordner" if name.lower().endswith(".zip") else "datei")
    target = _waiting_file(data_dir, entry)
    target.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with open(target, "wb") as out:
            for chunk in chunks:
                size += len(chunk)
                if size > uploads.MAX_BYTES:
                    raise uploads.UploadError(f"{name}: größer als 100 MB")
                out.write(chunk)
        if size == 0:
            raise uploads.UploadError(f"{name}: Datei ist leer")
    except BaseException:
        shutil.rmtree(target.parent, ignore_errors=True)
        raise
    with _locked(data_dir):
        items = _load(data_dir)
        items.append(entry)
        _save(data_dir, items)
    return entry


def add_unsorted(data_dir: Path, course: str) -> list[dict]:
    """Lose Dateien direkt unter <Kurs>/Eigene Dateien/ (ohne Kategorie) zum Einsortieren in den Eingang holen.
    Der Kurs steht fest, die KI wählt nur die Kategorie. Der Lernplan-Status zieht beim Ablegen mit (Eintrag „alt“)."""
    course = core.nfc(course)
    folder = (core.MIRROR_DIR / course / uploads.FOLDER).resolve()
    if core.MIRROR_DIR.resolve() not in folder.parents or not folder.is_dir():
        raise InboxError("Keine eigenen Dateien in diesem Kurs")
    hidden = set(studyhub.hidden_files())
    added = []
    for source in sorted(folder.iterdir()):
        relative = core.nfc(source.relative_to(core.MIRROR_DIR.resolve()).as_posix())
        if not source.is_file() or source.name.startswith(".") or relative in hidden:
            continue
        entry = _new(source.name, "datei", kurs=course, alt=relative)
        target = _waiting_file(data_dir, entry)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(source, target)
        added.append(entry)
    if not added:
        raise InboxError("Alle eigenen Dateien dieses Kurses sind schon einsortiert")
    with _locked(data_dir):
        items = _load(data_dir)
        items.extend(added)
        _save(data_dir, items)
    core.log(f"Eingang: {len(added)} lose Dateien aus {course} zum Einsortieren übernommen")
    return added


def add_folder(data_dir: Path, folder: Path) -> dict:
    """Ordner aus dem nativen Dialog: bleibt, wo er ist, und wird beim Ablegen mit Gliederung übernommen."""
    folder = folder.expanduser().resolve()
    if not folder.is_dir():
        raise InboxError(f"{folder.name}: Ordner nicht gefunden")
    entry = _new(folder.name, "ordner", quelle=str(folder))
    with _locked(data_dir):
        items = _load(data_dir)
        items.append(entry)
        _save(data_dir, items)
    return entry


def watch_dir(config: dict) -> Path | None:
    """Eingangsordner <Zielordner>/Eingang; None, solange kein Zielordner gewählt ist."""
    target = config.get("target_dir")
    return Path(target).expanduser() / WATCH_FOLDER if target else None


def scan_folder(data_dir: Path, folder: Path, seen: dict, log=core.log, now: float | None = None) -> list[dict]:
    """Fertige Dateien aus dem Eingangsordner in den Eingang übernehmen; dort werden sie danach entfernt.
    seen: Pfad → (Größe, Änderungszeit) aus der letzten Runde. Übernommen wird eine Datei erst, wenn sie sich
    seit der letzten Runde nicht geändert hat und SETTLE Sekunden alt ist (Downloads, Kopieren im Finder).
    Unterordner, versteckte und halb geladene Dateien bleiben liegen; nicht erlaubte Typen werden einmal
    protokolliert und bleiben ebenfalls liegen."""
    if not folder.is_dir():
        return []
    now = time.time() if now is None else now
    added, current = [], {}
    for path in sorted(folder.iterdir()):
        if path.name.startswith((".", "~$")) or path.suffix.lower() in PARTIAL or not path.is_file():
            continue
        stat = path.stat()
        key, signature = str(path), (stat.st_size, stat.st_mtime)
        rejected = ("abgelehnt", signature)
        if seen.get(key) == rejected:  # unverändert und schon gemeldet
            current[key] = rejected
            continue
        current[key] = signature
        if seen.get(key) != signature or now - stat.st_mtime < SETTLE or not stat.st_size:
            continue
        try:
            with open(path, "rb") as source:
                entry = add_file(data_dir, path.name, iter(lambda: source.read(1 << 20), b""))
        except uploads.UploadError as error:
            current[key] = rejected
            log(f"Eingang: {error} (bleibt im Eingangsordner)")
            continue
        path.unlink(missing_ok=True)
        added.append(entry)
    seen.clear()
    seen.update(current)
    return added


# --- Einordnen --------------------------------------------------------------------


def courses(files: list[Path]) -> dict[str, list[str]]:
    """Kursordner im Spiegel → Beispielpfade (ohne Kursnamen) als Hinweis für die KI; „Allgemein“ immer dabei."""
    result: dict[str, list[str]] = {GENERAL: []}
    for path in sorted(files):
        parts = path.relative_to(core.MIRROR_DIR).parts
        course = core.nfc(parts[0])
        samples = result.setdefault(course, [])
        if len(samples) < SAMPLES and len(parts) > 1:
            samples.append(core.nfc("/".join(parts[1:])))
    return result


def _excerpt(data_dir: Path, entry: dict) -> str:
    if entry["art"] == "ordner":
        source = Path(entry["quelle"]) if entry.get("quelle") else _waiting_file(data_dir, entry)
        try:
            if source.is_dir():
                names = [p.relative_to(source).as_posix() for p in sorted(source.rglob("*")) if p.is_file()]
            else:
                with zipfile.ZipFile(source) as archive:
                    names = [n for n in archive.namelist() if not n.endswith("/")]
        except (OSError, zipfile.BadZipFile):
            return ""
        return "Ordner mit den Dateien:\n" + "\n".join(names[:40])
    try:
        pages = ai.extract_pages(_waiting_file(data_dir, entry))
    except (ai.AIError, OSError):
        return ""
    return "\n".join(pages[:3]).strip()[:EXCERPT]


def schema(course_names: list[str]) -> dict:
    item = {
        "type": "object", "additionalProperties": False,
        "properties": {"nr": {"type": "integer"}, "kurs": {"type": "string", "enum": course_names},
                       "kategorie": {"type": "string", "enum": list(CATEGORIES)}, "sicher": {"type": "boolean"},
                       "grund": {"type": "string"}},
        "required": ["nr", "kurs", "kategorie", "sicher", "grund"],
    }
    return {"type": "object", "additionalProperties": False,
            "properties": {"ergebnisse": {"type": "array", "items": item}}, "required": ["ergebnisse"]}


def prompt(data_dir: Path, batch: list[dict], known: dict[str, list[str]]) -> str:
    lines = ["<kurse>"]
    for course, samples in known.items():
        lines.append(f"<kurs name=\"{course}\">" + ("\n" + "\n".join(samples) if samples else "") + "\n</kurs>")
    lines.append("</kurse>\n\n<dateien>")
    for nr, entry in enumerate(batch, 1):
        lines.append(f"<datei nr=\"{nr}\" name=\"{entry['name']}\">\n{_excerpt(data_dir, entry)}\n</datei>")
    lines.append("</dateien>")
    return "\n".join(lines)


def model_for(provider: str, configured: str | None) -> str | None:
    return CHEAP_MODEL.get(provider, configured)


def classify(data_dir: Path, batch: list[dict], known: dict[str, list[str]], provider: str,
             model: str | None) -> dict[str, dict]:
    """Eine KI-Anfrage für bis zu BATCH Einträge. Liefert id → {kurs, kategorie, sicher, grund}."""
    output = ai.complete(provider, SYSTEM, prompt(data_dir, batch, known), schema(list(known)), model)
    result = {}
    for item in output.get("ergebnisse", []):
        nr = item.get("nr")
        if isinstance(nr, int) and 1 <= nr <= len(batch) and item.get("kurs") in known \
                and item.get("kategorie") in CATEGORIES:
            result[batch[nr - 1]["id"]] = {k: item[k] for k in ("kurs", "kategorie", "sicher", "grund")}
    return result


def process(data_dir: Path, config: dict, files: list[Path], provider: str, model: str | None,
            log=lambda text: core.log(f"Eingang: {text}")) -> int:
    """Alle Einträge „pruefe“ einordnen; eindeutige gleich ablegen, die übrigen warten auf die Person.
    Liefert die Zahl der abgelegten Einträge."""
    pending = [e for e in entries(data_dir) if e["status"] == "pruefe"]
    if not pending:
        return 0
    all_known, placed = courses(files), 0
    # Einträge mit festem Kurs (lose Dateien aus einem Kurs) nur in diesem Kurs einordnen, die übrigen frei
    groups: dict[str | None, list[dict]] = {}
    for entry in pending:
        groups.setdefault(entry.get("kurs") if entry.get("kurs") in all_known else None, []).append(entry)
    batches = [(course, items[i:i + BATCH]) for course, items in groups.items() for i in range(0, len(items), BATCH)]
    for course, batch in batches:
        known = {course: all_known[course]} if course else all_known
        try:
            proposals, batch_error = classify(data_dir, batch, known, provider, model), ""
        except ai.AIError as failure:
            proposals, batch_error = {}, f"KI nicht erreichbar: {failure}"
            log(batch_error)
        for entry in batch:
            proposal = proposals.get(entry["id"])
            error = batch_error or ("" if proposal else "Die KI hat diese Datei nicht eingeordnet")
            if proposal and proposal["sicher"]:
                try:
                    place(data_dir, config, entry["id"], proposal["kurs"], proposal["kategorie"], proposal)
                    placed += 1
                    continue
                except (InboxError, uploads.UploadError) as failure:
                    error = str(failure)
            _update(data_dir, entry["id"], status="wartend", vorschlag=proposal, fehler=error)
    return placed


def _update(data_dir: Path, entry_id: str, **changes) -> dict:
    with _locked(data_dir):
        items = _load(data_dir)
        entry = _find(items, entry_id)
        entry.update(changes)
        _save(data_dir, items)
        return entry


# --- Ablegen, Rückgängig, Verwerfen ---------------------------------------------------


def place(data_dir: Path, config: dict, entry_id: str, course: str, category: str,
          proposal: dict | None = None) -> dict:
    """Eintrag ablegen (von der KI oder von Hand gewählt). Ordner/ZIP: Gliederung bleibt, Kategorie entfällt."""
    course = core.nfc(course)
    if category not in CATEGORIES:
        raise InboxError(f"Unbekannte Kategorie: {category}")
    entry = _find(entries(data_dir), entry_id)
    if entry["status"] == "abgelegt":
        raise InboxError("Schon einsortiert")
    if entry["art"] == "ordner":
        if course == GENERAL:
            (core.MIRROR_DIR / GENERAL).mkdir(parents=True, exist_ok=True)
        source = Path(entry["quelle"]) if entry.get("quelle") else _waiting_file(data_dir, entry)
        result = uploads.import_tree(config, course, source)
        target = {"kurs": course, "kategorie": "", "pfad": result["ordner"], "videos": result["videos"]}
        if not entry.get("quelle"):
            shutil.rmtree(source.parent, ignore_errors=True)
    else:
        source = _waiting_file(data_dir, entry)
        if not source.is_file():
            raise InboxError(f"{entry['name']}: Datei fehlt im Eingang")
        target = {"kurs": course, "kategorie": category, "pfad": uploads.place(config, course, category, source)}
        shutil.rmtree(source.parent, ignore_errors=True)
        if category == "Lernstrategie":
            _profile_hint()
    changes = {"status": "abgelegt", "ziel": target, "fehler": "", "zeit": time.time()}
    if entry.get("alt") and target.get("pfad") and entry["art"] == "datei":
        studyhub.move_file(entry["alt"], target["pfad"])  # Lernplan-Status und Ausblendung ziehen mit
        changes["alt"] = target["pfad"]
    if proposal is not None:
        changes["vorschlag"] = proposal
    return _update(data_dir, entry_id, **changes)


def undo(data_dir: Path, entry_id: str) -> dict:
    """Einzeldatei zurück in den Eingang (wartet dann mit dem bisherigen Vorschlag)."""
    entry = _find(entries(data_dir), entry_id)
    if entry["status"] != "abgelegt" or entry["art"] != "datei":
        raise InboxError("Lässt sich nicht rückgängig machen")
    source = (core.MIRROR_DIR / entry["ziel"]["pfad"]).resolve()
    if core.MIRROR_DIR.resolve() not in source.parents or not source.is_file():
        raise InboxError("Die Datei liegt nicht mehr dort (verschoben oder gelöscht)")
    name = source.name  # beim Ablegen evtl. umbenannt („Name (2).pdf“)
    target = data_dir / WAITING_DIR / entry_id / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(source, target)
    folder = source.parent
    while folder != core.MIRROR_DIR.resolve() and folder.name != uploads.FOLDER and not any(folder.iterdir()):
        folder.rmdir()  # leer gewordene Kategorie aufräumen
        folder = folder.parent
    core.log(f"Eingang: {entry['ziel']['pfad']} zurück in den Eingang")
    return _update(data_dir, entry_id, status="wartend", ziel=None, name=name)


def discard(data_dir: Path, entry_id: str) -> None:
    with _locked(data_dir):
        items = _load(data_dir)
        entry = _find(items, entry_id)
        if entry["status"] == "abgelegt":
            raise InboxError("Schon einsortiert: erst rückgängig machen")
        shutil.rmtree(data_dir / WAITING_DIR / entry_id, ignore_errors=True)
        _save(data_dir, [e for e in items if e["id"] != entry_id])


# --- Lernprofil --------------------------------------------------------------------


def _profile_hint() -> None:
    """Einmalig ein Verweis im Lernprofil, damit Claude (MCP) Strategiematerial findet."""
    try:
        if PROFILE_MARK in ki_kontext.read_profile()["lernprofil"]:
            return
        ki_kontext.update_profile(
            "Allgemein", f"- Material zu Lernstrategien: in StudyHub unter „{GENERAL}/{PROFILE_MARK}/“ und je Kurs "
                         f"unter „<Kurs>/{PROFILE_MARK}/“ (vom Eingang einsortiert).", append=True)
    except (ki_kontext.ProfileError, OSError) as error:
        core.log(f"Eingang: Lernprofil nicht ergänzt ({error})")
