"""Probeklausur auf Papier oder Tablet: Klausurbogen, Uhr, Austauschordner und Abgabe.

Alle Dateien eines Versuchs liegen unter `APP_DIR/reader/klausuren/<Versuch>/`: bogen.html, bogen.pdf, felder.json
(Lage der Antwortfelder), seiten/NN.jpg (Abgabe als Bilder), korrektur.html und korrektur.pdf. Der Stand steht am
Versuch in `papier`. Einzige Schreibstelle außerhalb, nur auf Klick: der Austauschordner (iCloud Drive oder
selbst gewählt). „Downloads“ wird nur gelesen, und nur nach Einschalten.
"""

import contextlib
import functools
import os
import re
import shutil
import time
from html import escape
from pathlib import Path

import ai
import app_platform
import core
import deps
import html_pdf
import page_images
from features.reader import exam_layout, mock_exam, past_exams, profiles
from features.reader.exam_layout import AnswerField

FOLDER = "klausuren"
SETTINGS = "klausurordner.json"
TEMPLATE = Path(__file__).parent / "bogen.html"
IMAGES = {".jpg", ".jpeg", ".png", ".heic"}
MAX_PAGES = 60
MAX_BYTES = 100_000_000
MAX_CHECKED = 20  # neueste PDFs in „Downloads“, deren Text nach der Kennung durchsucht wird
CHECKED_PAGES = 3
BLANK_PIXELS = 10  # so viele neue Punkte je Seite gelten noch als leer (siehe page_images.new_ink)
TEXTS = {
    "de": {"minuten": "Bearbeitungszeit", "min": "Minuten", "punkte": "Punkte", "name": "Name", "datum": "Datum",
           "aufgabe": "Aufgabe", "abschnitt": "Abschnitt", "erreicht": "Erreicht", "summe": "Summe",
           "ergebnis": "Ergebnis", "fortsetzung": "Fortsetzung", "seite": "Seite", "von": "von",
           "konto": "Konto", "soll": "Soll", "haben": "Haben", "nr": "Nr.",
           "unsicher": "Unsicher? Schreibe ein ! an den Rand. Ganz durchgestrichene Antworten zählen nicht.",
           "platz": "Reicht der Platz nicht, schreibe auf einem Zusatzblatt weiter und nenne dort die Aufgabe."},
    "en": {"minuten": "Time", "min": "minutes", "punkte": "points", "name": "Name", "datum": "Date",
           "aufgabe": "Question", "abschnitt": "Part", "erreicht": "Score", "summe": "Total",
           "ergebnis": "Result", "fortsetzung": "continued", "seite": "Page", "von": "of",
           "konto": "Account", "soll": "Debit", "haben": "Credit", "nr": "No.",
           "unsicher": "Not sure? Write a ! in the margin. Answers that are fully crossed out do not count.",
           "platz": "If you need more space, continue on an extra sheet and state the question there."},
}


def folder(data_dir: Path, attempt_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", attempt_id):
        raise ai.AIError("Unbekannte Probeklausur")
    return data_dir / FOLDER / attempt_id


def code(attempt_id: str) -> str:
    """Kurze Kennung auf jedem Blatt und im Dateinamen."""
    return f"SH-{attempt_id[:6].upper()}"


# --- Klausurbogen ---------------------------------------------------------------


def answer_field(task: dict, sheet: profiles.Sheet) -> dict:
    """Schreibraum einer Aufgabe: eigene Angabe, sonst Wortregel des Kursprofils, sonst Standard nach Punkten."""
    points = task.get("punkte") or 4
    if task.get("antwortfeld"):
        field = AnswerField.model_validate(task["antwortfeld"])
    else:
        text = task["frage"].casefold()
        rule = next((r for r in sheet.felder if points >= r.ab_punkte
                     and any(word.casefold() in text for word in r.woerter)), None)
        field = rule.feld if rule else AnswerField(art=sheet.standard)
    if task.get("zahl"):
        amount = field.umfang or min(12, max(5, round(points * 2)))
    else:
        # Umfang in Zeilen: rund eine Minute je Punkt, Karos sind 5 mm hoch, Schreibzeilen 8 bis 9 mm
        per_point, low, high = {"kariert": (3, 9, 48), "leer": (3, 9, 48), "liniert": (2, 5, 48),
                                "journal": (1.6, 6, 24), "tabelle": (1.4, 8, 24),
                                "t-konten": (0.6, 3, 9), "koordinaten": (0.2, 1, 3)}[field.art]
        amount = field.umfang or min(high, max(low, round(points * per_point)))
        if field.art == "t-konten" and not field.umfang:
            amount = -(-amount // 3) * 3  # drei Konten je Reihe, keine angebrochene Reihe
    return {"art": "kariert" if task.get("zahl") and field.art != "liniert" else field.art, "umfang": amount,
            "spalten": field.spalten}


def _number(value: float) -> str:
    return f"{value:g}"


def _table(table: dict) -> list[str]:
    """Lange Tabellen in Stücke teilen, damit jedes auf ein Blatt passt."""
    head = "".join(f"<th>{escape(cell)}</th>" for cell in table["spalten"])
    parts = []
    for start in range(0, len(table["zeilen"]), 25):
        rows = "".join("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
                       for row in table["zeilen"][start:start + 25])
        title = f"<caption>{escape(table['titel'])}</caption>" if table.get("titel") and not start else ""
        parts.append(f"<table class=daten>{title}<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>")
    return parts


def _cover(attempt: dict, course: str, minutes: int, sheet: profiles.Sheet, words: dict) -> str:
    sums: dict[str, float] = {}
    for task in attempt["aufgaben"]:
        key = task.get("abschnitt") or words["aufgabe"]
        sums[key] = sums.get(key, 0) + (task.get("punkte") or 0)
    total = attempt.get("gesamtpunkte") or sum(sums.values())
    rows = "".join(f"<tr><td>{escape(name)}</td><td>{_number(points)}</td><td></td></tr>"
                   for name, points in sums.items())
    facts = [f"{words['minuten']}: <b>{minutes} {words['min']}</b>"] if minutes else []
    if total:
        facts.append(f"<b>{_number(total)}</b> {words['punkte']}")
    points_table = (f"<table class=daten><thead><tr><th>{words['abschnitt']}</th>"
                    f"<th>{words['punkte'].capitalize()}</th><th>{words['erreicht']}</th></tr></thead><tbody>{rows}"
                    f"<tr class=summe><td>{words['summe']}</td>"
                    f"<td>{_number(total)}</td><td></td></tr></tbody></table>") if total else ""
    hints = "".join(f"<li>{escape(hint)}</li>" for hint in [*sheet.hinweise, words["unsicher"], words["platz"]])
    return (f"<div class='block deckblatt'><p class=kurs>{escape(course)}</p><h1>{escape(attempt['titel'])}</h1>"
            f"<p>{' · '.join(facts)}</p><p class=linien><span>{words['name']}</span><span>{words['datum']}</span></p>"
            f"<ul>{hints}</ul>{points_table}</div>")


def sheet_html(attempt: dict, course: str, minutes: int) -> str:
    """Bogen als HTML. Das Skript der Vorlage verteilt die Blöcke auf A4-Blätter und meldet die Lage der Felder.
    Enthält nie Lösungen, Punkteschema oder Zielwerte."""
    sheet = profiles.sheet(course)
    words = TEXTS[sheet.sprache]
    blocks, group, section = [_cover(attempt, course, minutes, sheet, words)], None, None
    for index, task in enumerate(attempt["aufgaben"]):
        if task.get("abschnitt") and task["abschnitt"] != section:
            section = task["abschnitt"]
            blocks.append(f"<h2 class='block bleibt'>{escape(section)}</h2>")
        case = task.get("gruppe")
        if case and case["id"] != group:
            if case.get("titel"):
                blocks.append(f"<h3 class='block bleibt'>{escape(case['titel'])}</h3>")
            blocks += [f"<p class='block text'>{escape(part)}</p>" for part in re.split(r"\n\s*\n", case["kontext"])]
            blocks += [f"<div class=block>{part}</div>" for table in case.get("tabellen", []) for part in _table(table)]
        group = case["id"] if case else None
        name = escape(str(task.get("nummer") or index + 1))
        points = f"<span class=punkte>{_number(task['punkte'])} {words['punkte']}</span>" if task.get("punkte") else ""
        question = (f"<div class='block frage bleibt'><p class=kopf><b>{words['aufgabe']} {name}</b>{points}</p>"
                    f"<p class=text>{escape(task['frage'])}</p></div>")
        if task.get("optionen"):
            options = "".join(f"<li><i></i>{escape(option)}</li>" for option in task["optionen"])
            blocks.append(f"{question}<ul class='block optionen' data-aufgabe={index}>{options}</ul>")
            continue
        field = answer_field(task, sheet)
        columns = escape("|".join(field["spalten"]))
        blocks.append(f"{question}<div class='block feld' data-aufgabe={index} data-name='{name}' "
                      f"data-art={field['art']} data-umfang={field['umfang']} data-spalten='{columns}'></div>")
        if task.get("zahl"):
            unit = escape(task["zahl"].get("einheit") or "")
            blocks.append(f"<p class='block ergebnis' data-aufgabe={index}>{words['ergebnis']}: <span></span> "
                          f"{unit}</p>")
    replace = {"@@BLOECKE@@": "\n".join(blocks), "@@SPRACHE@@": sheet.sprache,
               "@@FUSS@@": escape(f"{attempt['titel']} · {code(attempt['id'])}"),
               "@@SEITE@@": words["seite"], "@@VON@@": words["von"], "@@FORTSETZUNG@@": words["fortsetzung"],
               "@@KONTO@@": words["konto"], "@@SOLL@@": words["soll"], "@@HABEN@@": words["haben"],
               "@@NR@@": words["nr"]}
    template = TEMPLATE.read_text(encoding="utf-8")
    return re.sub("@@[A-Z]+@@", lambda match: replace[match.group()], template)


def _original_pages(attempt: dict, target: Path) -> None:
    """Altklausur: die Originalseiten der Aufgaben, ohne eigenen Bogen."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PdfReadError

    first = attempt["aufgaben"][0]
    source = deps.mirror_path(first["pfad"])
    pages = sorted({page for task in attempt["aufgaben"] for page in task.get("seiten") or [task["seite"]]})
    solutions = {(task.get("loesungsquelle") or {}).get("seite") for task in attempt["aufgaben"]
                 if (task.get("loesungsquelle") or {}).get("pfad") == first["pfad"]}
    if solutions & set(pages):
        raise ai.AIError("In dieser PDF stehen Aufgaben und Lösungen auf denselben Seiten. Übe sie mit Sofortfeedback")
    try:
        reader, writer = PdfReader(source), PdfWriter()
        for page in pages:
            writer.add_page(reader.pages[page - 1])
        writer.write(target)
    except (OSError, PdfReadError, IndexError):
        raise ai.AIError("Die Original-PDF ist nicht lesbar") from None


# --- Versuch --------------------------------------------------------------------


def start(data_dir: Path, course: str, *, revision: int | None = None, draft_id: str | None = None,
          exam_id: str | None = None) -> dict:
    """Versuch anlegen und Bogen erzeugen. Die Uhr läuft erst, wenn die Person sie startet."""
    if exam_id:
        exam, minutes = past_exams.get(data_dir, course, exam_id), 0
        draft = {"id": f"alt:{exam_id}", "titel": exam["titel"]}
        attempt = mock_exam._start_attempt(data_dir, course, 0, past_exams.questions(exam), draft=draft, mode="papier")
    else:
        config = exam_layout.get(data_dir, course)
        attempt = mock_exam.start_from_layout(data_dir, course, config, revision or 0, draft_id, mode="papier")
        minutes = config["layout"]["minuten"]
    target = folder(data_dir, attempt["id"])
    target.mkdir(parents=True, exist_ok=True)
    try:
        if exam_id:
            _original_pages(attempt, target / "bogen.pdf")
        else:
            (target / "bogen.html").write_text(sheet_html(attempt, course, minutes), encoding="utf-8")
            fields = html_pdf.render(target / "bogen.html", target / "bogen.pdf", "window.FELDER")
            core.save_json(target / "felder.json", {"felder": fields})
    except (ai.AIError, html_pdf.PdfError) as error:
        discard(data_dir, course, attempt["id"])
        raise ai.AIError(str(error)) from None
    paper = {"code": code(attempt["id"]), "minuten": minutes, "start": None, "summe": 0.0, "original": bool(exam_id)}
    return change(data_dir, course, attempt["id"], lambda a: a.update(papier=paper))


def change(data_dir: Path, course: str, attempt_id: str, action) -> dict:
    """Laufenden Papier-Versuch unter der Sperre ändern."""
    file = data_dir / mock_exam.FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        attempt = mock_exam._attempt(courses, course, attempt_id)
        if attempt.get("modus") != "papier":
            raise ai.AIError("Diese Probeklausur wird nicht auf Papier geschrieben")
        action(attempt)
        core.save_json(file, courses)
        return attempt


def discard(data_dir: Path, course: str, attempt_id: str) -> None:
    """Nicht ausgewerteten Versuch ohne Wertung entfernen, samt Dateien (die Kopie im Austauschordner bleibt).
    Sofort geprüfte Antworten bleiben in Fehlerliste und Lernereignissen."""
    file = data_dir / mock_exam.FILE_NAME
    with core.locked(file):
        courses = core.load_json(file, {})
        attempt = mock_exam._attempt(courses, course, attempt_id)
        if attempt["bewertung"] is not None:
            raise ai.AIError("Eine ausgewertete Probeklausur lässt sich nicht verwerfen")
        del courses[course]
        core.save_json(file, courses)
    shutil.rmtree(folder(data_dir, attempt_id), ignore_errors=True)


def clock(data_dir: Path, course: str, attempt_id: str, running: bool, minutes: int | None = None) -> dict:
    """Uhr starten oder anhalten. Vor dem ersten Start lässt sich die Zeit ändern (0 = ohne Limit)."""
    def switch(attempt: dict) -> None:
        paper = attempt["papier"]
        if paper.get("abgabe"):
            raise ai.AIError("Die Klausur ist schon abgegeben")
        if minutes is not None and not paper["start"] and not paper["summe"]:
            paper["minuten"] = minutes
        _stop(paper)
        paper["start"] = time.time() if running else None

    return change(data_dir, course, attempt_id, switch)


def _stop(paper: dict) -> None:
    if paper.get("start"):
        paper["summe"] += max(0.0, time.time() - paper["start"])
    paper["start"] = None


# --- Austauschordner ------------------------------------------------------------


def exchange_folder(data_dir: Path) -> Path | None:
    """Ordner, den das iPad auch sieht: selbst gewählt, sonst iCloud Drive › StudyHub Klausuren."""
    chosen = core.load_json(data_dir / SETTINGS, {}).get("ordner")
    if chosen:
        return Path(chosen)
    cloud = app_platform.cloud_dir()
    return cloud / "StudyHub Klausuren" if cloud else None


def folder_label(target: Path) -> str:
    """Ordner so nennen, wie ihn Finder und „Dateien“ zeigen."""
    if target == app_platform.downloads_dir():
        return "Downloads"
    cloud = app_platform.cloud_dir()
    if cloud and target.is_relative_to(cloud):
        return " › ".join(["iCloud Drive", *target.relative_to(cloud).parts])
    return str(target).replace(str(Path.home()), "~")


def choose_folder(data_dir: Path) -> None:
    chosen = app_platform.choose_folder("Ordner, den dein Tablet auch sieht (iCloud Drive, OneDrive …)")
    if chosen:
        core.update_json(data_dir / SETTINGS, {"ordner": str(chosen)})


def _file_name(attempt: dict) -> str:
    title = re.sub(r"[^\w .()-]+", "-", core.nfc(attempt["titel"])).strip()[:80]
    return f"{title} {attempt['papier']['code']}.pdf"


def share(data_dir: Path, course: str, attempt: dict) -> Path:
    """Bogen in den Austauschordner legen. Eine dort schon beschriebene Fassung bleibt unangetastet."""
    target_folder = exchange_folder(data_dir)
    if target_folder is None:
        raise ai.AIError("Kein iCloud Drive gefunden. Wähle zuerst einen Ordner, den dein Tablet auch sieht")
    target = target_folder / _file_name(attempt)
    try:
        target_folder.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copyfile(folder(data_dir, attempt["id"]) / "bogen.pdf", target)
    except OSError as error:
        raise ai.AIError(f"Der Ordner ist nicht beschreibbar ({error.strerror})") from None
    change(data_dir, course, attempt["id"], lambda a: a["papier"].update(geteilt=time.time()))
    return target


def print_copy(data_dir: Path, attempt: dict) -> Path:
    """Kopie mit sprechendem Namen für Vorschau, reMarkable und GoodNotes."""
    source = folder(data_dir, attempt["id"]) / "bogen.pdf"
    target = source.with_name(_file_name(attempt))
    if not target.exists():
        shutil.copyfile(source, target)
    return target


def watches_downloads(data_dir: Path) -> bool:
    return bool(core.load_json(data_dir / SETTINGS, {}).get("downloads"))


def watch_downloads(data_dir: Path, on: bool) -> None:
    """Per AirDrop geschickte Klausuren in „Downloads“ erkennen. macOS fragt beim ersten Zugriff um Erlaubnis,
    deshalb nur auf Klick."""
    if on:
        try:
            next(os.scandir(app_platform.downloads_dir()), None)
        except PermissionError:
            raise ai.AIError("StudyHub darf „Downloads“ nicht lesen. Erlaube es unter Systemeinstellungen › "
                             "Datenschutz & Sicherheit › Dateien & Ordner › StudyHub und klicke noch einmal") from None
        except OSError:
            raise ai.AIError("Der Ordner „Downloads“ wurde nicht gefunden") from None
    core.update_json(data_dir / SETTINGS, {"downloads": on})


def found(data_dir: Path, attempt: dict) -> Path | None:
    """Neueste beschriebene Fassung im Austauschordner oder in „Downloads“, nie der leere Bogen selbst."""
    paper = attempt.get("papier") or {}
    if paper.get("abgabe"):
        return None
    hits = _named(exchange_folder(data_dir), paper["code"]) if paper.get("geteilt") else []
    if watches_downloads(data_dir):
        hits += _named(app_platform.downloads_dir(), paper["code"], _created(data_dir, attempt))
    try:
        source = folder(data_dir, attempt["id"]) / "bogen.pdf"
        original = (source.stat().st_size, ai.file_hash(source))
        hits = sorted(((p.stat().st_mtime, p) for p in hits if p.stat().st_size), reverse=True)
        return next((p for _, p in hits if p.stat().st_size != original[0] or ai.file_hash(p) != original[1]), None)
    except OSError:
        return None


def _created(data_dir: Path, attempt: dict) -> float:
    try:
        return (folder(data_dir, attempt["id"]) / "bogen.pdf").stat().st_mtime
    except OSError:
        return time.time()


def _named(target: Path | None, code: str, since: float | None = None) -> list[Path]:
    """PDFs mit der Kennung im Namen. Mit `since` zählt auch die gedruckte Kennung in neueren Dateien, denn
    Notiz-Apps benennen den Export manchmal um."""
    try:
        with os.scandir(target) if target else contextlib.nullcontext([]) as entries:
            files = [(Path(e.path), e.stat()) for e in entries if e.name.lower().endswith(".pdf") and e.is_file()]
    except OSError:
        return []
    named = [file for file, _ in files if code.casefold() in core.nfc(file.name).casefold()]
    if since is None:
        return named
    recent = sorted(((info.st_mtime_ns, info.st_size, file) for file, info in files
                     if file not in named and info.st_mtime >= since and 0 < info.st_size <= MAX_BYTES), reverse=True)
    return named + [file for changed, size, file in recent[:MAX_CHECKED] if code in _printed(file, changed, size)]


@functools.lru_cache(maxsize=200)
def _printed(file: Path, changed: int, size: int) -> str:
    """Text der ersten Seiten ohne Leerraum. `changed` und `size` gehören zum Schlüssel: Jede Fassung wird nur
    einmal gelesen, obwohl das Fenster alle paar Sekunden nachsieht."""
    from pypdf import PdfReader

    try:
        return "".join("".join(page.extract_text().split()) for page in PdfReader(file).pages[:CHECKED_PAGES])
    except Exception as error:  # fremde Dateien: pypdf scheitert an defekten PDFs auf viele Arten
        core.log(f"Klausur: eine PDF in „Downloads“ ist nicht lesbar ({type(error).__name__})")
        return ""


# --- Abgabe ---------------------------------------------------------------------


def submit(data_dir: Path, course: str, attempt: dict, files: list[Path]) -> dict:
    """PDF oder Fotos übernehmen und als Seitenbilder ablegen. Bis zur Auswertung ist eine neue Abgabe möglich."""
    if attempt["bewertung"] is not None:
        raise ai.AIError("Diese Probeklausur ist schon ausgewertet")
    if not files:
        raise ai.AIError("Keine Datei ausgewählt")
    if any(f.suffix.lower() not in IMAGES | {".pdf"} for f in files):
        raise ai.AIError("Abgeben kannst du PDF-Dateien und Fotos (JPG, PNG, HEIC)")
    if sum(f.stat().st_size for f in files) > MAX_BYTES:
        raise ai.AIError("Die Abgabe ist größer als 100 MB")
    images: list[bytes] = []
    try:
        for file in files:
            if file.suffix.lower() == ".pdf":
                images += page_images.pdf_pages(file, 1, MAX_PAGES + 1)[1]
            else:
                images.append(page_images.photo(file))
    except page_images.PageImageError as error:
        raise ai.AIError(str(error)) from None
    if not 0 < len(images) <= MAX_PAGES:
        raise ai.AIError(f"Eine Abgabe hat 1 bis {MAX_PAGES} Seiten")
    empty = _empty_pages(data_dir, attempt)
    if empty and set(images) <= set(empty):  # gleicher Zeichenweg, gleiches Bild
        raise ai.AIError("Auf diesen Seiten ist keine Schrift zu sehen, es ist der leere Bogen. Sichere die "
                         "beschriebene Fassung in deiner Notiz-App und gib sie noch einmal ab, notfalls als Fotos")
    blank = _looks_blank(images, empty)
    target = folder(data_dir, attempt["id"]) / "seiten"
    fresh = target.with_name("seiten.neu")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    for number, image in enumerate(images, 1):
        (fresh / f"{number:02}.jpg").write_bytes(image)

    def hand_in(current: dict) -> None:
        if current["bewertung"] is not None or current["abgegeben"]:
            raise ai.AIError("Diese Probeklausur ist schon ausgewertet")
        paper = current["papier"]
        _stop(paper)
        paper.pop("lesung", None)
        paper["abgabe"] = {"zeit": time.time(), "seiten": len(images), "name": ", ".join(f.name for f in files)[:200],
                            "pdf": all(f.suffix.lower() == ".pdf" for f in files), "leer": blank}
        shutil.rmtree(target, ignore_errors=True)
        fresh.rename(target)

    return change(data_dir, course, attempt["id"], hand_in)


def _empty_pages(data_dir: Path, attempt: dict) -> list[bytes]:
    try:
        return page_images.pdf_pages(folder(data_dir, attempt["id"]) / "bogen.pdf", 1, MAX_PAGES + 1)[1]
    except page_images.PageImageError:
        return []


def _looks_blank(images: list[bytes], empty: list[bytes]) -> bool:
    """Leerer Bogen, den eine App neu gesichert hat. Nur ein Verdacht: Ein einzelnes kleines Kreuz fällt auch darunter,
    deshalb warnt das Fenster und lehnt nicht ab."""
    if len(images) != len(empty):
        return False
    ink = (page_images.new_ink(image, page) for image, page in zip(images, empty, strict=True))
    return all(points is not None and points <= BLANK_PIXELS for points in ink)


def fields(data_dir: Path, attempt_id: str) -> list[dict]:
    """Lage der Antwortfelder auf dem Bogen, als Anteile der Seite."""
    return core.load_json(folder(data_dir, attempt_id) / "felder.json", {}).get("felder") or []


def busy_lock(data_dir: Path, attempt_id: str) -> Path:
    """Gemeinsame Sperre für Lesen, Bewerten und Einspruch. Die Oberfläche erkennt daran einen laufenden Schritt."""
    return data_dir / f"auswertung-{attempt_id}"


def busy(data_dir: Path, attempt_id: str) -> bool:
    lock = busy_lock(data_dir, attempt_id)
    return app_platform.is_locked(lock.with_name(f".{lock.name}.lock"))


def pages(data_dir: Path, attempt_id: str) -> list[Path]:
    return sorted((folder(data_dir, attempt_id) / "seiten").glob("*.jpg"))
