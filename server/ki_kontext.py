"""KI-Einweisung: bringt neue KI-Instanzen auf Stand (Orte, Zustand, Fehlerbilder) und hält fest, was sie
über die Person lernen (Lernprofil) und auf der Installation ändern (Änderungsprotokoll).

Genutzt vom MCP-Server (studyhub_guide, studyhub_status, studyhub_diagnose, Lernprofil, log_change).
Liest nie den Schlüsselbund: Ein Zugriff aus dem MCP-Prozess kann einen macOS-Dialog auslösen, und Secrets
gehören ohnehin nicht in KI-Antworten. Probleme mit Zugangsdaten erkennt die Diagnose an den Protokollen.

Daten unter <Datenordner>/projektpaket/ (künftiger Baustein „projektpaket“, Art Kontext):
  lernprofil.md, aenderungen.md, patches/ (gesicherte lokale Code-Änderungen), versionen/ (Sicherungen).
"""

import re
import time
import tomllib
from datetime import datetime
from pathlib import Path

import ai
import core
import markdown_docs

ROOT = Path(__file__).resolve().parent.parent
GUIDE_DOC = ROOT / "docs" / "ki-einweisung.md"
ERRORS_DOC = ROOT / "docs" / "fehlerbilder.md"
LOG_LINES = 2000  # so viele Zeilen von ILIAS-Sync.log durchsucht die Diagnose
LOG_DAYS = 7  # ältere Protokollzeilen gelten als erledigt
STALE_HOURS = 24  # letzter erfolgreicher Abgleich älter: Warnung
MAX_PROFILE = 30_000  # Zeichen des ganzen Lernprofils
KEEP_VERSIONS = 20  # Sicherungen des Lernprofils
RECENT_CHANGES = 10

PROFILE_TEMPLATE = """# Lernprofil

Freiwillige Angaben dieser Person, auch in StudyHub unter Einstellungen zu ändern. KI-Instanzen lesen sie vor dem
Coachen und ergänzen sie nur nach Rückfrage (MCP: read_learning_profile, update_learning_profile). Keine Vermutungen
über Lerntyp, Motivation oder Gesundheit eintragen. Ältere Fassungen liegen unter versionen/.

## Allgemein

- Studiengang und Semester:
- So hilft mir eine Erklärung:
- Sprache der Erklärungen:
"""

CHANGES_TEMPLATE = """# Änderungsprotokoll

Jede Anpassung dieser Installation durch eine KI-Instanz, neueste unten. Code-Änderungen zusätzlich als
Patch unter patches/ sichern: Ein Update ersetzt den Programmordner.
"""


# --- Orte ---------------------------------------------------------------------


def data_dir() -> Path:
    """Datenordner des Bausteins; wird zur Laufzeit gelesen (Tests und --demo setzen APP_DIR um)."""
    return core.APP_DIR / "projektpaket"


def profile_file() -> Path:
    return data_dir() / "lernprofil.md"


def changes_file() -> Path:
    return data_dir() / "aenderungen.md"


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def locations(config: dict) -> dict:
    return {
        "programm": str(ROOT),
        "datenordner": str(core.APP_DIR),
        "spiegel": str(core.MIRROR_DIR),
        "zielordner": config.get("target_dir") or "(nicht eingerichtet)",
        "markdown": str(markdown_docs.MD_DIR),
        "ki_cache": str(core.APP_DIR / "KI"),
        "lernprofil": str(profile_file()),
        "aenderungsprotokoll": str(changes_file()),
        "patches": str(data_dir() / "patches"),
        "protokoll_abgleich": str(core.LOG_FILE),
        "protokoll_pferd": str(core.PFERD_LOG),
        "mcp_server": str(ROOT / "server" / "mcp_server.py"),
    }


def guide(config: dict, demo: bool = False) -> str:
    """Einweisung (docs/ki-einweisung.md) plus echte Pfade dieser Installation und letzte Änderungen."""
    text = GUIDE_DOC.read_text(encoding="utf-8").rstrip()
    rows = "\n".join(f"| {key} | `{value}` |" for key, value in locations(config).items())
    changes = recent_changes()
    lines = [text, "", "## Diese Installation", "",
             f"Version {version()}{' · Demo-Daten' if demo else ''}.", "", "| Was | Pfad |", "|---|---|", rows, "",
             "## Letzte Änderungen an dieser Installation", ""]
    lines += [f"- {c}" for c in changes] or ["- noch keine (Änderungsprotokoll leer)"]
    return "\n".join(lines) + "\n"


# --- Zustand ------------------------------------------------------------------


def _log_lines(path: Path, limit: int) -> list[str]:
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]


def _stamp(line: str) -> float | None:
    """Zeitpunkt einer Zeile aus core.log („YYYY-MM-DD HH:MM:SS  …“)."""
    try:
        return datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return None


def last_sync(lines: list[str] | None = None, now: float | None = None) -> dict:
    """Letzter Abgleich laut Protokoll: Zeile, Zeit, erfolgreich, Alter des letzten Erfolgs in Stunden."""
    now = now or time.time()
    lines = [line for line in (lines if lines is not None else _log_lines(core.LOG_FILE, LOG_LINES))
             if "  ILIAS: " in line]
    if not lines:
        return {"letzter": None, "erfolgreich": None, "letzter_erfolg": None, "stunden_seit_erfolg": None}
    successes = [line for line in lines if "  ILIAS: abgeglichen" in line]
    success_time = _stamp(successes[-1]) if successes else None
    return {
        "letzter": lines[-1],
        "erfolgreich": "  ILIAS: abgeglichen" in lines[-1],
        "letzter_erfolg": successes[-1][:19] if successes else None,
        "stunden_seit_erfolg": round((now - success_time) / 3600, 1) if success_time else None,
    }


def markdown_coverage(files: list[tuple[Path, str]]) -> dict:
    """Markdown-Fassungen der lesbaren Dateien: vorhanden (Text), von Claude übertragen, gescannt, fehlt.
    Prüft nur den Kopf der .md-Datei (schnell), nicht ob der Inhalt noch zum Original passt."""
    counts = {"lesbar": 0, "text": 0, "claude": 0, "gescannt": 0, "fehlt": 0}
    for path, relative in files:
        if path.suffix.lower() not in markdown_docs.EXTENSIONS:
            continue
        counts["lesbar"] += 1
        head = markdown_docs.read_header(markdown_docs.md_path(relative))
        counts[head["art"] if head and head["art"] in counts else "fehlt"] += 1
    return counts


def status(config: dict, state: dict, files: list[tuple[Path, str]], schedule_active: bool | None,
           claude_code: bool, demo: bool = False) -> dict:
    """Überblick für KI-Instanzen. Enthält keine Secrets und liest den Schlüsselbund nicht."""
    courses = config.get("courses", {})
    return {
        "version": version(),
        "demo": demo,
        "eingerichtet": bool(config.get("uni_id") and config.get("target_dir")),
        "zielordner": config.get("target_dir") or None,
        "zielordner_vorhanden": bool(config.get("target_dir")) and Path(config["target_dir"]).is_dir(),
        "abgleich": {**last_sync(), "intervall_minuten": config.get("interval_minutes"),
                     "hintergrund_job": schedule_active, "fehlversuche": state.get("crawl_failures", 0)},
        "kurse": {"bekannt": len(courses), "synchronisiert": sum(1 for c in courses.values() if c.get("sync"))},
        "dateien_im_spiegel": len(files),
        "markdown": markdown_coverage(files),
        "funktionen": {"telegram": bool(config.get("telegram")), "goodnotes": bool(config.get("goodnotes")),
                       "notion": bool(config.get("notion")), "claude_code": claude_code},
        "ki_anbieter": config.get("ai_provider", ai.DEFAULT_PROVIDER),
        "zugangsdaten": "nicht geprüft (der MCP-Server liest den Schlüsselbund nicht; Probleme zeigt "
                        "studyhub_diagnose anhand der Protokolle)",
        "lernprofil": profile_file().exists(),
        "aenderungen": len(recent_changes(limit=10_000)),
    }


# --- Diagnose -----------------------------------------------------------------

ENTRY = re.compile(r"^### (F\d+) · (.+)$", re.M)
FIELD = re.compile(r"^- \*\*(Symptom|Erkennung|Bereich|Ursache|Prüfung|Lösung):\*\* (.+(?:\n  .+)*)", re.M)


def error_patterns(text: str | None = None) -> list[dict]:
    """Einträge aus docs/fehlerbilder.md: id, titel, symptom, erkennung (Regex oder None), ursache, pruefung,
    loesung."""
    text = text if text is not None else ERRORS_DOC.read_text(encoding="utf-8")
    heads = list(ENTRY.finditer(text))
    entries = []
    for i, head in enumerate(heads):
        body = text[head.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        fields = {name: " ".join(value.split()) for name, value in FIELD.findall(body)}
        pattern = fields.get("Erkennung", "").strip()
        entries.append({
            "id": head.group(1), "titel": head.group(2).strip(), "symptom": fields.get("Symptom"),
            "erkennung": pattern.strip("`") if pattern.startswith("`") else None,
            "bereich": fields.get("Bereich"), "ursache": fields.get("Ursache"), "pruefung": fields.get("Prüfung"),
            "loesung": fields.get("Lösung"),
        })
    return entries


def _matches(entries: list[dict], lines: list[str], now: float, failed_run: bool, pferd: list[str],
             last_success: float | None = None) -> list[dict]:
    """Fehlerbilder in den Protokollen: ILIAS-Sync.log der letzten LOG_DAYS Tage, das PFERD-Protokoll nur,
    wenn der letzte Abgleich gescheitert ist (es enthält immer nur den letzten Lauf). Fehler des Abgleichs,
    nach denen ein Abgleich gelungen ist, gelten als nicht mehr aktuell."""
    recent, current = [], None
    for line in lines:
        current = _stamp(line) or current  # Folgezeilen (Traceback) gehören zur letzten Zeitangabe
        if current and now - current < LOG_DAYS * 86400:
            recent.append((current, line))
    sources = recent + ([(None, line) for line in pferd] if failed_run else [])
    found = []
    for entry in entries:
        if not entry["erkennung"]:
            continue
        try:
            pattern = re.compile(entry["erkennung"], re.I)
        except re.error:
            continue
        hits = [(stamp, line) for stamp, line in sources if pattern.search(line)]
        if hits:
            stamp, line = hits[-1]
            current = not (entry.get("bereich") == "Abgleich" and stamp and last_success and stamp < last_success)
            found.append({"id": entry["id"], "titel": entry["titel"], "treffer": len(hits), "aktuell": current,
                          "letzte_zeile": line.strip()[:400],
                          "zeit": time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp)) if stamp else "letzter Lauf",
                          "ursache": entry["ursache"], "pruefung": entry["pruefung"], "loesung": entry["loesung"]})
    return found


def diagnose(config: dict, state: dict, files: list[tuple[Path, str]], schedule_active: bool | None,
             demo: bool = False, now: float | None = None) -> dict:
    """Prüfungen plus Abgleich der Protokolle mit docs/fehlerbilder.md."""
    now = now or time.time()
    checks = []

    def check(name: str, ok: bool | None, detail: str, level: str = "warnung") -> None:
        checks.append({"name": name, "status": "info" if ok is None else ("ok" if ok else level), "detail": detail})

    target = config.get("target_dir")
    check("Einrichtung", bool(config.get("uni_id") and target),
          "Uni-ID und Zielordner gesetzt" if config.get("uni_id") and target
          else "Uni-ID oder Zielordner fehlt: StudyHub öffnen und die Einrichtung abschließen", "fehler")
    if target:
        check("Zielordner", Path(target).is_dir(), target if Path(target).is_dir()
              else f"{target} nicht erreichbar (Laufwerk, iCloud Drive?)", "fehler")
    check("Spiegel", bool(files), f"{len(files)} Dateien" if files else "leer: noch kein erfolgreicher Abgleich")
    lines = _log_lines(core.LOG_FILE, LOG_LINES)
    sync = last_sync(lines, now)
    if demo:
        check("Abgleich", None, "Demo-Daten: kein Abgleich mit ILIAS")
    elif sync["letzter"] is None:
        check("Abgleich", False, "noch kein Abgleich im Protokoll")
    else:
        age = sync["stunden_seit_erfolg"]
        fresh = sync["erfolgreich"] and age is not None and age < STALE_HOURS
        detail = f"letzter: {sync['letzter'][:16]}, " + ("erfolgreich" if sync["erfolgreich"] else "gescheitert")
        if age is not None:
            detail += f"; letzter Erfolg vor {age} Stunden"
        check("Abgleich", fresh, detail, "warnung" if sync["erfolgreich"] else "fehler")
    failures = state.get("crawl_failures", 0)
    check("Fehlversuche in Folge", failures == 0, f"{failures}")
    if schedule_active is None:
        check("Hintergrund-Job", None, "nicht prüfbar (nicht am Mac oder Demo)")
    else:
        check("Hintergrund-Job", schedule_active, "aktiv" if schedule_active else
              "aus: neue Dateien kommen nur bei offener App (Einstellungen › Automatisch im Hintergrund)")
    coverage = markdown_coverage(files)
    check("Markdown-Fassungen", None, f"{coverage['text'] + coverage['claude']} von {coverage['lesbar']} lesbaren "
          f"Dateien, {coverage['gescannt']} gescannt, {coverage['fehlt']} fehlen (entstehen im Hintergrund)")

    successes = [_stamp(line) for line in lines if "  ILIAS: abgeglichen" in line]
    found = _matches(error_patterns(), lines, now, sync["erfolgreich"] is False, _log_lines(core.PFERD_LOG, 400),
                     max(filter(None, successes), default=None))
    for f in found:
        if not f["aktuell"]:
            f["hinweis"] = "vor dem letzten erfolgreichen Abgleich, vermutlich erledigt"
    worst = {c["status"] for c in checks} | ({"warnung"} if any(f["aktuell"] for f in found) else set())
    result = "fehler" if "fehler" in worst else "warnung" if "warnung" in worst else "ok"
    return {"ergebnis": result, "pruefungen": checks, "fehlerbilder": found,
            "hinweis": "Fehlerbilder stammen aus docs/fehlerbilder.md; die vollständigen Protokolle stehen unter "
                       f"{core.LOG_FILE} und {core.PFERD_LOG}."}


# --- Lernprofil ---------------------------------------------------------------

SECTION = re.compile(r"^## (.+)$", re.M)


class ProfileError(ValueError):
    pass


def read_profile(section: str | None = None) -> dict:
    file = profile_file()
    text = file.read_text(encoding="utf-8") if file.exists() else PROFILE_TEMPLATE
    sections = [m.group(1).strip() for m in SECTION.finditer(text)]
    if not section:
        return {"lernprofil": text, "abschnitte": sections, "angelegt": file.exists()}
    body = _section(text, section)
    if body is None:
        raise ProfileError(f"Abschnitt „{section}“ gibt es nicht. Vorhanden: {', '.join(sections)}")
    return {"abschnitt": section, "inhalt": body.strip(), "abschnitte": sections}


def _section(text: str, name: str) -> str | None:
    span = _section_span(text, name)
    return text[span[0]:span[1]] if span else None


def _section_span(text: str, name: str) -> tuple[int, int] | None:
    """(Anfang, Ende) des Inhalts unter „## name“ (ohne Überschrift); Vergleich ohne Groß-/Kleinschreibung."""
    heads = list(SECTION.finditer(text))
    for i, head in enumerate(heads):
        if core.nfc(head.group(1).strip()).casefold() == core.nfc(name.strip()).casefold():
            return head.end(), heads[i + 1].start() if i + 1 < len(heads) else len(text)
    return None


def update_profile(section: str, markdown: str, append: bool = False) -> dict:
    """Abschnitt „## section“ ersetzen oder ergänzen (fehlt er, kommt er ans Ende). Vorher wird gesichert."""
    section = " ".join(section.split())
    if not section or "#" in section:
        raise ProfileError("Abschnittsname ohne # angeben, z. B. „Allgemein“ oder den Kursnamen")
    body = markdown.strip()
    if re.search(r"^#{1,2} ", body, re.M):
        raise ProfileError("Im Abschnitt nur Überschriften ab ### verwenden; Abschnitte sind ## Überschriften")
    file = profile_file()
    with core.locked(file):  # App und MCP-Server schreiben beide
        old = file.read_text(encoding="utf-8") if file.exists() else PROFILE_TEMPLATE
        span = _section_span(old, section)
        if span is None:
            new = old.rstrip() + f"\n\n## {section}\n\n{body}\n"
        else:
            current = old[span[0]:span[1]].strip()
            content = f"{current}\n{body}" if append and current else body
            new = old[:span[0]] + f"\n\n{content}\n" + ("\n" if span[1] < len(old) else "") + old[span[1]:]
        if len(new) > MAX_PROFILE:
            raise ProfileError(f"Lernprofil würde zu lang ({len(new)} von höchstens {MAX_PROFILE} Zeichen): "
                               "zusammenfassen")
        backup = _backup(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(new, encoding="utf-8")
        core.log(f"KI: Lernprofil, Abschnitt „{section}“ {'ergänzt' if append else 'aktualisiert'}")
        return {"gespeichert": True, "abschnitt": section, "modus": "ergänzt" if append else "ersetzt",
                "sicherung": str(backup) if backup else None}


def clear_profile() -> None:
    """Lernprofil samt seinen Sicherungen löschen: Wer seine Angaben entfernt, will sie nicht in versionen/ behalten."""
    file = profile_file()
    with core.locked(file):
        file.unlink(missing_ok=True)
        for old in (data_dir() / "versionen").glob(f"{file.stem}-*.md"):
            old.unlink()
    core.log("KI: Lernprofil gelöscht")


def _backup(file: Path) -> Path | None:
    if not file.exists():
        return None
    folder = data_dir() / "versionen"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{file.stem}-{time.strftime('%Y%m%d-%H%M%S')}.md"
    n = 2
    while target.exists():
        target, n = folder / f"{file.stem}-{time.strftime('%Y%m%d-%H%M%S')}-{n}.md", n + 1
    target.write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    for old in sorted(folder.glob(f"{file.stem}-*.md"))[:-KEEP_VERSIONS]:
        old.unlink()
    return target


# --- Änderungsprotokoll -------------------------------------------------------


def log_change(title: str, description: str, undo: str, files: list[str] | None = None) -> dict:
    """Eintrag ins Änderungsprotokoll (neueste unten)."""
    title = " ".join(title.split())
    file = changes_file()
    text = file.read_text(encoding="utf-8") if file.exists() else CHANGES_TEMPLATE
    stamp = time.strftime("%Y-%m-%d %H:%M")
    entry = [f"## {stamp} · {title}", "", f"- **Was und warum:** {description.strip()}"]
    if files:
        entry.append(f"- **Dateien:** {', '.join(files)}")
    entry.append(f"- **Rückgängig:** {undo.strip()}")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text.rstrip() + "\n\n" + "\n".join(entry) + "\n", encoding="utf-8")
    core.log(f"KI: Änderung protokolliert: {title}")
    return {"gespeichert": True, "eintrag": f"{stamp} · {title}", "datei": str(file)}


def recent_changes(limit: int = RECENT_CHANGES) -> list[str]:
    file = changes_file()
    if not file.exists():
        return []
    return [m.group(1).strip() for m in SECTION.finditer(file.read_text(encoding="utf-8"))][-limit:]
