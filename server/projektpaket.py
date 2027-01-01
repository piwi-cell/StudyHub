"""Projektpaket je Kurs: das vollständige Kursmaterial für Claude-Projekte und andere KI-Werkzeuge.

Ein Paket liegt sichtbar im Kursordner des Zielordners (`<Zielordner>/<Kurs>/Projektpaket/`):
  INHALT.md      Inhaltsverzeichnis aller Dateien mit festen Ankern, Links auf Markdown und Original
  STUDYHUB.md    KI-Einweisung (wie MCP studyhub_guide)
  KURS.md        Kurskontext: Klausurtermin, Lernstand je Dokument, Lernprofil
  Markdown/      je Dokument der vollständige Text, jede Seite unter ihrem Anker, z. B. „## [VL03 · F12]“
  Originale/     nur Dateien, die im Kursordner fehlen oder dort veraltet sind (sonst Link auf den Kursordner)
Nichts wird gekürzt. Seiten ohne Text stehen mit Hinweis auf das Original im Paket.

Anker: Präfix nach Art (VL Vorlesung, Ü Übung/Tutorium, D weitere Dokumente, E eigene Dateien) und Nummer,
möglichst die aus dem Dateinamen. Einmal vergeben, bleibt ein Anker für diese Datei fest (anker.json im
Datenordner des Bausteins), auch wenn neue Dateien dazukommen. Seiten: F (Folie) bei Vorlesungen, sonst S.
Aufgaben (A2, A2b) werden in Übungen aus dem Text erkannt (heuristisch); ohne Treffer gilt der Seitenanker.
"""

import re
import shutil
import time
from pathlib import Path

import ai
import core
import ki_kontext
import library
import markdown_docs
import ordnung
import studyhub
import uploads

FOLDER = "Projektpaket"
COPIES = "Originale"
MD_FOLDER = "Markdown"
MARKER = "<!-- studyhub-projektpaket"
PREFIXES = {"VL": "Vorlesungen", "Ü": "Übungsblätter und Aufgaben", "T": "Tutorien", "L": "Lösungen",
            "K": "Klausuren", "D": "Weitere Dokumente", "E": "Eigene Dateien"}
SCHEMA = 2  # Fassung der Anker-Regeln; ältere anker.json werden einmal neu vergeben (2: T, L, K getrennt)
NUMBER = re.compile(r"(?<!\d)(\d{1,2})(?!\d)")
ORGA = re.compile(r"deckblatt|raum|zoom|organisat|termin|anmeld|syllabus|modulbeschreibung|semesterplan", re.I)
KLAUSUR = re.compile(r"klausur|\bexams?\b|midterm", re.I)
LOESUNG = re.compile(r"lösung|loesung|solution", re.I)
TUTORIUM = re.compile(r"tutori", re.I)
NO_NUMBER = {"D", "E"}  # fortlaufend statt Nummer aus dem Dateinamen (sonst Lücken wie D01, D03, D07)
PAGE = re.compile(r"^## Seite (\d+)\s*$", re.M)
TASKS = [  # Zeilenanfänge, die eine Aufgabe beginnen
    re.compile(r"^\W{0,4}(?:Aufgabe|Exercise|Problem|Task|Frage|Question)\s*(\d{1,2})(?!\d)", re.I),  # Aufgabe 2
    re.compile(r"^\W{0,4}(\d{1,2})\.\s*(?:Aufgabe|Exercise|Problem|Task)\b", re.I),  # 2. Aufgabe
    re.compile(r"^\W{0,4}A\s?(\d{1,2})\s*[:.)]"),  # A2: Zinssätze
    re.compile(r"^\W{0,4}(I{1,3}|IV|VI{0,3}|IX|X)\s*[:.)]\s+\S"),  # II: Matrizen
]
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
SUBTASK = re.compile(r"^\s*\(?([a-h])\)\s+\S")
ANCHOR = re.compile(r"\[?\s*(VL|Ü|UE|U|T|L|K|D|E)\s*(\d{1,3})"
                    r"\s*(?:[·\-:,/]\s*|\s+)(F|S|A)\s*(\d{1,4})\s*([a-h]?)\s*\]?",
                    re.I)


class PackageError(ValueError):
    pass


# --- Orte und Dateien ---------------------------------------------------------


def anchors_file() -> Path:
    return ki_kontext.data_dir() / "anker.json"


def package_dir(config: dict, course: str) -> Path:
    """<Zielordner>/<Kursordner>/Projektpaket. Ohne Zielordner gibt es kein Paket."""
    root = library.library_dir(config)
    if root is None:
        raise PackageError("Kein Zielordner eingerichtet: Das Projektpaket liegt im Kursordner des Zielordners")
    return root / course / FOLDER


def course_files(course: str) -> list[tuple[Path, str]]:
    """Alle Dateien des Kurses im Spiegel (auch in StudyHub ausgeblendete), wie der Abgleich sie kopiert."""
    root = core.MIRROR_DIR / course
    if not root.is_dir():
        return []
    files = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(core.MIRROR_DIR)
        if path.is_file() and not path.name.startswith("~$") and not any(p.startswith(".") for p in relative.parts):
            files.append((path, core.nfc(relative.as_posix())))
    return files


def courses() -> list[str]:
    if not core.MIRROR_DIR.is_dir():
        return []
    return sorted((core.nfc(p.name) for p in core.MIRROR_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")),
                  key=str.casefold)


def _folder(relative: str) -> str:
    return "/".join(relative.split("/")[1:-1])


def prefix_of(relative: str) -> str:
    """Art einer Datei, zuerst nach Dateiname, dann nach Ordner: Organisatorisches (Deckblatt, Raumplan,
    Links) ist D; Klausuren K, Lösungen L, Tutorien T, Übungen Ü, Vorlesungen VL, sonst D."""
    folder, name = _folder(relative), relative.rsplit("/", 1)[-1]
    if studyhub.is_own(folder):
        return "E"
    if ORGA.search(name) or Path(name).suffix.lower() in (".url", ".webloc"):
        return "D"
    rules = [("K", KLAUSUR), ("L", LOESUNG), ("T", TUTORIUM), ("Ü", studyhub.UEBUNG), ("VL", studyhub.VORLESUNG)]
    for text in (name, folder):
        for prefix, pattern in rules:
            if pattern.search(text):
                return prefix
    return "D"


def _store() -> dict:
    store = core.load_json(anchors_file(), {})
    return store if store.get("_schema") == SCHEMA else {"_schema": SCHEMA}  # alte Regeln: einmal neu vergeben


# --- Anker --------------------------------------------------------------------


def assign(course: str, files: list[tuple[Path, str]]) -> dict[str, str]:
    """Anker der Dateien (Pfad → „VL03“); neue Dateien bekommen neue Anker, vorhandene bleiben."""
    store = _store()
    known: dict[str, str] = store.get(course, {})
    used = {a for a in known.values()}
    new = [rel for _, rel in files if rel not in known]
    paths = {rel: path for path, rel in files}

    def day(relative: str) -> int:
        try:
            return int(paths[relative].stat().st_mtime // 86400)
        except OSError:
            return 0

    def number(relative: str) -> int | None:
        if prefix_of(relative) in NO_NUMBER:
            return None
        match = NUMBER.search(Path(relative).stem)
        return int(match.group(1)) if match else None

    # erst Dateien mit Nummer im Namen (die Nummer übernehmen), dann die übrigen wie in der App: Datum, Name
    for relative in sorted(new, key=lambda r: (number(r) is None, number(r) or 0,
                                               day(r) if number(r) is None else 0, ordnung.natural(r))):
        prefix = prefix_of(relative)
        wanted = number(relative)
        if wanted is None or f"{prefix}{wanted:02d}" in used:
            taken = [int(a[len(prefix):]) for a in used if a.startswith(prefix) and a[len(prefix):].isdigit()]
            wanted = max(taken, default=0) + 1
        known[relative] = f"{prefix}{wanted:02d}"
        used.add(known[relative])
    if new:
        store[course] = known
        ki_kontext.data_dir().mkdir(parents=True, exist_ok=True)
        core.save_json(anchors_file(), store)
    return {rel: known[rel] for _, rel in files}


def anchors_for(paths: list[str]) -> dict[str, str]:
    """Anker für Pfade aus mehreren Kursen (für die Oberfläche); vergibt fehlende."""
    by_course: dict[str, list[tuple[Path, str]]] = {}
    for relative in paths:
        by_course.setdefault(relative.split("/", 1)[0], []).append((core.MIRROR_DIR / relative, relative))
    anchors = {}
    for course, files in by_course.items():
        anchors.update(assign(course, files))
    return anchors


def rename_folder(old: str, new: str) -> None:
    """Kursordner umbenannt: Anker ziehen mit (gleiche Nummern)."""
    store = _store()
    if old not in store:
        return
    store[new] = {core.moved_path(path, old, new) or path: anchor for path, anchor in store.pop(old).items()}
    core.save_json(anchors_file(), store)


def page_letter(anchor: str) -> str:
    return "F" if anchor.startswith("VL") else "S"


def parse_anchor(text: str) -> tuple[str, str, int, str]:
    """„[VL03 · F12]“, „VL3 F12“, „Ü04 · A2b“ → (Dokument-Anker, Art F|S|A, Nummer, Teilaufgabe)."""
    match = ANCHOR.search(text.strip())
    if not match:
        raise PackageError(f"Anker nicht erkannt: {text} (Form wie [VL03 · F12] oder [Ü04 · A2b])")
    prefix = {"UE": "Ü", "U": "Ü"}.get(match.group(1).upper(), match.group(1).upper())
    kind = match.group(3).upper()
    return f"{prefix}{int(match.group(2)):02d}", "S" if kind == "F" else kind, int(match.group(4)), \
        match.group(5).lower()


# --- Inhalte ------------------------------------------------------------------


def pages(path: Path, relative: str) -> tuple[dict[int, str], int, str]:
    """Text je Seite aus der Markdown-Fassung, Seitenzahl, Art (text | claude | gescannt)."""
    text, art = markdown_docs.ensure(path, relative)
    parts = PAGE.split(text)
    found = {int(parts[i]): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    total = max(found, default=1)
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader

            total = max(total, len(PdfReader(path).pages))
        except Exception:  # Seitenzahl ist nur ein Zusatz: beschädigte PDFs wie bisher behandeln
            pass
    elif not found and text.strip():
        found = {1: re.sub(r"^# .*\n+", "", text.strip())}
    return found, total, art


def _task_number(line: str) -> int | None:
    for pattern in TASKS:
        if match := pattern.match(line):
            value = match.group(1)
            return ROMAN[value] if value in ROMAN else int(value)
    return None


def mark_tasks(anchor: str, page_text: str, state: dict) -> tuple[str, list[str]]:
    """Aufgaben im Seitentext mit Ankern versehen (### [Ü04 · A2], #### [Ü04 · A2b]); nichts wird entfernt.
    state ({"task": 0, "sub": "", "seen": set()}) trägt die laufende Aufgabe über Seitengrenzen. Kommt eine
    Aufgabe erneut vor (Lösungsfolien wiederholen sie), heißt der Anker „… (Fortsetzung)“; get_task liefert
    alle Teile zusammen."""
    out, tasks = [], []

    def heading(level: str, key: str) -> None:
        if key in state["seen"]:
            out.append(f"{level} [{anchor} · {key}] (Fortsetzung)")
        else:
            state["seen"].add(key)
            tasks.append(key)
            out.append(f"{level} [{anchor} · {key}]")

    for line in page_text.splitlines():
        if (task := _task_number(line)) is not None:
            if task != state["task"]:
                state.update(task=task, sub="")
                heading("###", f"A{task}")
        elif state["task"] and (sub := SUBTASK.match(line)):
            letter = sub.group(1)
            if letter == "a" or (state["sub"] and ord(letter) == ord(state["sub"]) + 1):
                state["sub"] = letter
                heading("####", f"A{state['task']}{letter}")
        out.append(line)
    return "\n".join(out), tasks


def document_markdown(anchor: str, relative: str, page_texts: dict[int, str], total: int, art: str,
                      original_link: str) -> tuple[str, dict[str, int]]:
    """Markdown eines Dokuments mit Seiten- und Aufgabenankern. Liefert (Text, Aufgabe → Seite)."""
    name = relative.rsplit("/", 1)[-1]
    letter = page_letter(anchor)
    lines = [f'{MARKER} quelle="{relative.replace(chr(34), "")}" anker={anchor} -->',
             f"# [{anchor}] {Path(name).stem}", "",
             f"Quelle: `{relative}` · Original: [{name}](<{original_link}>) · {total} Seiten"]
    if art == "gescannt":
        lines.append("> Gescannte PDF: Der Text unten ist unvollständig. Inhalte stehen im Original (Seiten als "
                     "Bild, MCP view_pages).")
    tasks: dict[str, int] = {}
    state = {"task": 0, "sub": "", "seen": set()}
    for number in range(1, total + 1):
        text = page_texts.get(number, "")
        lines += ["", f"## [{anchor} · {letter}{number}]", ""]
        if not text:
            lines.append(f"_(kein Text auf dieser Seite, Inhalt nur im Original, Seite {number})_")
            continue
        if not anchor.startswith("VL"):  # Aufgaben in Übungen, Tutorien, Lösungen, Klausuren, Dokumenten
            text, found = mark_tasks(anchor, text, state)
            for task in found:
                tasks.setdefault(task, number)
        lines.append(text)
    return "\n".join(lines) + "\n", tasks


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\n\r\t]+', " ", name).strip()[:100] or "Dokument"


def _same(a: Path, b: Path) -> bool:
    try:
        sa, sb = a.stat(), b.stat()
    except OSError:
        return False
    return sa.st_size == sb.st_size and abs(sa.st_mtime - sb.st_mtime) < 2


# --- Paket bauen --------------------------------------------------------------


def build(course: str, config: dict) -> dict:
    """Paket eines Kurses anlegen oder auffrischen. Liefert Zahlen und Pfad."""
    files = course_files(course)
    if not files:
        raise PackageError(f"Kurs „{course}“ hat keine Dateien im Spiegel")
    target = package_dir(config, course)
    course_dir = target.parent
    anchors = assign(course, files)
    hidden = studyhub.hidden_files()
    (target / MD_FOLDER).mkdir(parents=True, exist_ok=True)

    rows, written, copied = [], set(), set()
    for path, relative in files:
        anchor = anchors[relative]
        inner = relative.split("/", 1)[1]  # Pfad im Kursordner
        if _same(course_dir / inner, path):
            original = f"../{inner}"
        else:  # fehlt im Kursordner oder ist dort eine ältere Fassung: aktuelle Fassung ins Paket kopieren
            copy = target / COPIES / inner
            if not _same(copy, path):
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, copy)
            copied.add(copy)
            original = f"{COPIES}/{inner}"
        row = {"anker": anchor, "pfad": relative, "name": path.name, "original": original, "seiten": None,
               "art": None, "aufgaben": {}, "markdown": None, "ausgeblendet": relative in hidden}
        if path.suffix.lower() in markdown_docs.EXTENSIONS:
            try:
                texts, total, art = pages(path, relative)
            except ai.AIError as error:
                row["art"] = f"nicht lesbar ({error})"
            else:
                md_name = f"{anchor} – {_safe(Path(path.name).stem)}.md"
                text, tasks = document_markdown(anchor, relative, texts, total, art, f"../{original}")
                md = target / MD_FOLDER / md_name
                if not md.exists() or md.read_text(encoding="utf-8") != text:
                    md.write_text(text, encoding="utf-8")
                written.add(md)
                row.update(seiten=total, art=art, aufgaben=tasks, markdown=f"{MD_FOLDER}/{md_name}")
        rows.append(row)

    removed = _cleanup(target, written, copied)
    (target / "INHALT.md").write_text(index_markdown(course, rows), encoding="utf-8")
    (target / "STUDYHUB.md").write_text(_guide(config), encoding="utf-8")
    (target / "KURS.md").write_text(course_markdown(course, rows), encoding="utf-8")
    core.log(f"Projektpaket: {course} ({len(rows)} Dateien, {len(written)} als Markdown)")
    return {"kurs": course, "pfad": str(target), "dateien": len(rows), "markdown": len(written),
            "gescannt": sum(1 for r in rows if r["art"] == "gescannt"), "kopiert": len(copied),
            "entfernt": removed, "aufgaben": sum(len(r["aufgaben"]) for r in rows)}


def _cleanup(target: Path, written: set[Path], copied: set[Path]) -> int:
    """Eigene, nicht mehr gebrauchte Dateien des Pakets entfernen (nur Markdown mit Kennung und Kopien)."""
    removed = 0
    for md in (target / MD_FOLDER).glob("*.md"):
        if md not in written and md.read_text(encoding="utf-8", errors="replace").startswith(MARKER):
            md.unlink()
            removed += 1
    copies = target / COPIES
    for file in sorted(copies.rglob("*"), reverse=True) if copies.exists() else []:
        if file.is_file() and file not in copied:
            file.unlink()
            removed += 1
        elif file.is_dir() and not any(file.iterdir()):
            file.rmdir()
    return removed


def refresh_existing(config: dict) -> int:
    """Hintergrund: vorhandene Pakete nach einem Abgleich auffrischen. Legt keine neuen an."""
    root = library.library_dir(config)
    if root is None:
        return 0
    done = 0
    for course in courses():
        if (root / course / FOLDER / "INHALT.md").exists():
            try:
                build(course, config)
                done += 1
            except (PackageError, OSError) as error:
                core.log(f"Projektpaket: {course} nicht aufgefrischt ({error})")
    return done


# --- Texte des Pakets ---------------------------------------------------------


def _tasks_short(tasks: dict[str, int]) -> str:
    return ", ".join(tasks) if tasks else ""


def index_markdown(course: str, rows: list[dict]) -> str:
    with_text = sum(1 for r in rows if r["markdown"])
    copied = any(r["original"].startswith(COPIES + "/") for r in rows)
    lines = [
        f"# Inhaltsverzeichnis: {course}", "",
        f"Erzeugt von StudyHub am {time.strftime('%d.%m.%Y %H:%M')}. Vollständig: {len(rows)} Dateien, davon "
        f"{with_text} mit Textfassung unter `{MD_FOLDER}/`. Nichts ist gekürzt; Originale liegen im Kursordner "
        f"(Links `../…`)" + (f", fehlende oder neuere Fassungen unter `{COPIES}/`." if copied else "."), "",
        "**So zitierst du:** `[VL03 · F12]` = Vorlesung 3, Folie 12 · `[Ü04 · A2b]` = Übungsblatt 4, Aufgabe 2b · "
        "`[L04 · A2b]` = Lösung zu Blatt 4 · `[T03 · A1]` = Tutorium 3 · `[K02 · A5]` = Klausur 2 · "
        "`[D01 · S3]` = Dokument 1, Seite 3. Die Nummer stammt möglichst aus dem Dateinamen (Übung_4 → Ü04); ist sie "
        "vergeben, gilt die nächste freie. Die Anker stehen als Überschriften in den Markdown-Dateien und bleiben "
        "fest, auch wenn neue Dateien dazukommen. Über MCP liefern `get_slide` und `get_task` genau diese Stelle; "
        "`get_task` fasst wiederholte Teile („Fortsetzung“, z. B. in Lösungsfolien) zusammen.",
        "", "Dieser Ordner wird von StudyHub erzeugt und aufgefrischt: eigene Notizen bitte außerhalb ablegen.",
    ]
    for prefix, title in PREFIXES.items():
        group = sorted((r for r in rows if r["anker"].startswith(prefix)), key=lambda r: r["anker"])
        if not group:
            continue
        tasks = prefix != "VL"
        lines += ["", f"## {title} ({prefix})", "",
                  "| Anker | Dokument | Seiten | Text | Original |" + (" Aufgaben |" if tasks else ""),
                  "|---|---|---|---|---|" + ("---|" if tasks else "")]
        for r in group:
            title_cell = f"[{_cell(Path(r['name']).stem)}](<{r['markdown']}>)" if r["markdown"] else _cell(r["name"])
            if folder := _folder(r["pfad"]):  # gleiche Dateinamen in verschiedenen Ordnern unterscheidbar
                title_cell += f" · {_cell(folder)}"
            if r["ausgeblendet"]:
                title_cell += " (in StudyHub ausgeblendet)"
            art = {"text": "ja", "claude": "ja (von Claude übertragen)", "gescannt": "gescannt, siehe Original"}.get(
                r["art"], r["art"] or "–")
            cells = [r["anker"], title_cell, str(r["seiten"] or "–"), _cell(art),
                     f"[{_cell(r['name'])}](<{r['original']}>)"]
            if tasks:
                cells.append(_tasks_short(r["aufgaben"]) or "–")
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def course_markdown(course: str, rows: list[dict]) -> str:
    state = studyhub.load_state()
    exam = studyhub.load_exams().get(core.nfc(course))
    lines = [f"# Kurs: {course}", "", f"Stand {time.strftime('%d.%m.%Y %H:%M')}.",
             f"Klausur: {exam}" if exam else "Klausur: kein Termin eingetragen", "",
             "## Lernstand je Dokument", "", "| Anker | Dokument | Status | Notiz |", "|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: r["anker"]):
        if _folder(r["pfad"]).split("/")[0] == uploads.SUMMARY_FOLDER:
            continue
        s = state.get(r["pfad"], {})
        lines.append(f"| {r['anker']} | {_cell(Path(r['name']).stem)} | {s.get('status', 'offen')} | "
                     f"{_cell(' '.join(s.get('notiz', '').split()))} |")
    profile = ki_kontext.read_profile()["lernprofil"]
    lines += ["", "## Lernprofil", "", "Aus `lernprofil.md` (pflegen über MCP update_learning_profile):", "",
              re.sub(r"^#", "##", profile.split("\n", 1)[1].strip() if "\n" in profile else profile, flags=re.M)]
    return "\n".join(lines) + "\n"


def _guide(config: dict) -> str:
    intro = ("> Dieses Projektpaket ist das vollständige Material eines Kurses. Lies zuerst `INHALT.md`, zitiere mit "
             "den Ankern (z. B. [VL03 · F12]) und nimm Inhalte nur aus den Markdown-Dateien und Originalen. "
             "Die folgende Einweisung beschreibt die App StudyHub, aus der das Paket stammt.\n\n")
    return intro + ki_kontext.guide(config)


# --- Abrufen (MCP) ------------------------------------------------------------


def find_anchor(anchor: str, course: str | None = None) -> tuple[str, str, Path]:
    """Dokument-Anker → (Kurs, Pfad, Datei). Ohne Kurs muss der Anker eindeutig sein."""
    store = _store()
    wanted = core.nfc(course).casefold() if course else None
    candidates = [c for c in store if c != "_schema" and (not wanted or core.nfc(c).casefold() == wanted)]
    hits = [(c, rel) for c in candidates for rel, a in store[c].items() if a == anchor]
    if not hits:
        raise PackageError(f"Anker {anchor} unbekannt" + (f" in {course}" if course else "") +
                           ". Erst get_course_index bzw. build_project_package für den Kurs aufrufen.")
    if len(hits) > 1:
        raise PackageError(f"Anker {anchor} gibt es in mehreren Kursen ({', '.join(c for c, _ in hits)}): Kurs angeben")
    found_course, relative = hits[0]
    path = core.MIRROR_DIR / relative
    if not path.is_file():
        raise PackageError(f"{relative} ({anchor}) liegt nicht mehr im Spiegel")
    return found_course, relative, path


def get_slide(anchor_text: str, course: str | None = None, context: int = 0) -> dict:
    doc, kind, number, _sub = parse_anchor(anchor_text)
    if kind == "A":
        return get_task(anchor_text, course)
    found_course, relative, path = find_anchor(doc, course)
    texts, total, art = pages(path, relative)
    if not 1 <= number <= total:
        raise PackageError(f"{doc} hat {total} Seiten")
    letter = page_letter(doc)
    parts = []
    for n in range(max(1, number - context), min(total, number + context) + 1):
        parts.append(f"## [{doc} · {letter}{n}]\n\n{texts.get(n) or '(kein Text auf dieser Seite)'}")
    result = {"anker": f"[{doc} · {letter}{number}]", "kurs": found_course, "pfad": relative, "seite": number,
              "seiten": total, "text": "\n\n".join(parts)}
    if art == "gescannt" or not texts.get(number):
        result["hinweis"] = "Kaum Text: Seite mit view_pages als Bild ansehen."
    return result


def get_task(anchor_text: str, course: str | None = None) -> dict:
    doc, kind, number, sub = parse_anchor(anchor_text)
    found_course, relative, path = find_anchor(doc, course)
    if kind != "A":
        return get_slide(anchor_text, course)
    texts, total, art = pages(path, relative)
    text, _ = document_markdown(doc, relative, texts, total, art, "")
    wanted = f"[{doc} · A{number}{sub}]"
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.lstrip("#").strip() in (wanted, f"{wanted} (Fortsetzung)")]
    if not starts:
        raise PackageError(f"Aufgabe {wanted} nicht erkannt. Aufgaben in {doc}: siehe INHALT.md; sonst mit "
                           f"Seitenanker wie [{doc} · S1] lesen.")
    parts = []
    for start in starts:
        level = len(lines[start]) - len(lines[start].lstrip("#"))
        body = []
        for line in lines[start + 1:]:
            heading = len(line) - len(line.lstrip("#"))
            if heading and heading <= level and "· A" in line:  # nächste Aufgabe gleicher oder höherer Ebene
                break
            body.append(line)  # Seitenwechsel („## [Ü04 · S3]“) bleiben drin, die Aufgabe läuft weiter
        parts.append(f"{lines[start]}\n" + "\n".join(_trim_page_tail(body)).strip())
    return {"anker": wanted, "kurs": found_course, "pfad": relative, "seite": _page_of(lines, starts[0], doc),
            "seiten_mit_teilen": [_page_of(lines, s, doc) for s in starts], "text": "\n\n".join(parts)}


def _trim_page_tail(body: list[str]) -> list[str]:
    """Angefangene nächste Seite ohne Inhalt der Aufgabe abschneiden (nur Seitenanker und Fußzeile wie „Page 2“)."""
    heads = [i for i, line in enumerate(body) if line.startswith("## [")]
    if heads and all(len(line.strip()) <= 12 for line in body[heads[-1] + 1:]):
        return body[:heads[-1]]
    return body


def _page_of(lines: list[str], index: int, doc: str) -> int | None:
    for line in reversed(lines[:index]):
        if match := re.match(rf"^## \[{re.escape(doc)} · [FS](\d+)\]$", line):
            return int(match.group(1))
    return None


def course_index(course: str, config: dict) -> str:
    """INHALT.md eines Kurses, ohne das Paket zu schreiben (vergibt aber Anker)."""
    files = course_files(course)
    if not files:
        raise PackageError(f"Kurs „{course}“ hat keine Dateien im Spiegel")
    anchors = assign(course, files)
    hidden = studyhub.hidden_files()
    rows = []
    for path, relative in files:
        row = {"anker": anchors[relative], "pfad": relative, "name": path.name, "original": relative,
               "seiten": None, "art": None, "aufgaben": {}, "markdown": None, "ausgeblendet": relative in hidden}
        if path.suffix.lower() in markdown_docs.EXTENSIONS:
            try:
                texts, total, art = pages(path, relative)
                _, tasks = document_markdown(anchors[relative], relative, texts, total, art, "")
                row.update(seiten=total, art=art, aufgaben=tasks, markdown=relative)
            except ai.AIError as error:
                row["art"] = f"nicht lesbar ({error})"
        rows.append(row)
    return index_markdown(course, rows)
