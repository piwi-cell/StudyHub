"""Gliederung der Kursdateien nach Art (Vorlesung, Übung, Altklausur …), allein aus Pfad und Dateiname.

Gilt für alle Kurse und jede Herkunft (ILIAS, Eigene Dateien, ecoreps) mit denselben Regeln: Wer eine Datei
hinzufügt oder umbenennt, ändert nur den Namen, nie die Regeln. Nichts wird verschoben, die Ordner im Spiegel und im
Zielordner bleiben wie sie sind. Das Ergebnis dient der Anzeige im Tab „Dokumente“ (studyhub.overview) und später
der KI-Sortierung, die nur Unklares („Sonstiges“) nachbessert.

classify(relative) → {"art", "nr", "jahr", "termin", "loesung"}
  art      eine der ARTEN
  nr       Nummer aus dem Namen (Vorlesung 05, Übungsblatt 3, Kapitel23), sonst None
  jahr     Jahr einer Altklausur (…2019_T1…), sonst None
  termin   1 oder 2 bei Altklausuren (T1, T2), sonst None
  loesung  True bei Lösungen (Musterlösung, Loesungen, Solution); sie gehören zum Blatt bzw. zur Klausur
"""

import re
from pathlib import PurePosixPath

import uploads

ARTEN = ("Vorlesung", "Übung", "Altklausur", "Organisatorisches", "Formelsammlung", "Lernstrategie", "ecoreps",
         "Import", "Zusammenfassung", "Nicht einsortiert", "Sonstiges")
OWN = {  # Kategorien unter „Eigene Dateien“ (uploads.CATEGORIES) → Art; Lösungen hängen an der Aufgabe, siehe unten
    "Skript": "Vorlesung", "Übung": "Übung", "Altklausur": "Altklausur", "Lösung": "Übung",
    "Lernstrategie": "Lernstrategie", "Organisatorisches": "Organisatorisches", "Formelsammlung": "Formelsammlung",
    "Sonstiges": "Sonstiges",
}

LOESUNG = re.compile(r"l(?:ö|oe)sung|solution|musterl", re.I)
KLAUSUR = re.compile(r"klausur|\bexams?\b|midterm|probeklausur", re.I)
ORGA = re.compile(r"deckblatt|raum|zoom|organisat|termin|anmeld|syllabus|modulbeschreibung|semesterplan|"
                  r"taschenrechner|hilfsmittel|pr(?:ü|ue)fungsordnung|informationen zur|wochenplan|auslastung|"
                  r"konzeptsprechstunde", re.I)
UEBUNG = re.compile(r"tutori|übung|uebung|aufgabe|exercise|tutorial|blatt|quiz", re.I)  # Quiz auch im Vorlesungsordner
VORLESUNG = re.compile(r"vorlesung|folien|skript|lecture|slides|\blec\s?\d|kapitel|chapter", re.I)
FORMEL = re.compile(r"formelsammlung|spickzettel|merkblatt|cheat ?sheet", re.I)
FOLDER_ORGA = re.compile(r"informationen zur|organisat|taschenrechner|hilfsmittel", re.I)  # „Ersttermin“ ist keins
NUMBER = re.compile(r"(?:vorlesung|lecture|lec|kap(?:itel)?|chapter|blatt|übung|uebung|tutorium|exercise)"
                    r"\D{0,12}?(?<!\d)(\d{1,2})(?!\d)", re.I)
# Fallbacks, wenn kein Stichwort aus NUMBER passt: „Ex 01“, „Tut3“, „Woche 2“, „Aufgaben_1“, „L05“, „E10“,
# „MAN 301_2026_04_…“, „03 - Titel“. Datum und „Teil 2“ zählen nicht.
EXERCISE = re.compile(r"(?<![a-zäöü])(?:ex|tut|vl|ue|ü|ps|week|woche|session|sitzung|lektion|einheit|unit|"
                      r"aufgaben?)[ _.\-]{0,3}(\d{1,2})(?!\d)", re.I)
LETTER = re.compile(r"(?<![A-Za-zÄÖÜäöü])[LE](\d{1,2})(?!\d)")  # nur groß: „L05“, „Example Solution E10“
NOT_A_NUMBER = re.compile(r"(?<!\d)\d{1,2}[.\-_]\d{1,2}[.\-_](?:\d{4}|\d{2})?(?!\d)|(?<!\d)\d{1,2}\.\d{1,2}\.|"
                          r"(?:teil|part)[ _]?\d{1,2}", re.I)
SEGMENT = re.compile(r"(?:^|[ _\-(])(\d{2})(?=$|[ _\-)])|^(\d{1,2})(?=[ _\-)]|\.(?!\d))")
YEAR = re.compile(r"(?<!\d)(20[0-3]\d)(?!\d)")
TERM = re.compile(r"(?<![a-z])T\s?([12])(?!\d)", re.I)


def _own_art(parts: tuple[str, ...]) -> str | None:
    """Art nach der Kategorie-Ordnung unter „Eigene Dateien“, sonst None (lose Datei oder Import mit Gliederung)."""
    if len(parts) > 3 and parts[1] == uploads.FOLDER and parts[2] in OWN:
        return OWN[parts[2]]
    return None


def number_of(stem: str) -> int | None:
    """Laufende Nummer einer Vorlesung oder Übung aus dem Dateinamen, sonst None."""
    if found := NUMBER.search(stem) or EXERCISE.search(stem) or LETTER.search(stem):
        return int(found.group(1))
    found = SEGMENT.search(NOT_A_NUMBER.sub(" ", stem))
    return int(found.group(1) or found.group(2)) if found else None


def classify(relative: str) -> dict:
    parts = PurePosixPath(relative).parts
    name = parts[-1]
    folders = " / ".join(parts[1:-1])
    stem = PurePosixPath(name).stem
    loesung = bool(LOESUNG.search(name)) or (len(parts) > 3 and parts[1] == uploads.FOLDER and parts[2] == "Lösung")

    art = None
    if len(parts) > 2 and parts[1] == uploads.SUMMARY_FOLDER:
        art = "Zusammenfassung"
    elif len(parts) > 2 and parts[1] == "ecoreps":
        art = "ecoreps"
    elif own := _own_art(parts):
        art = own
    elif len(parts) > 3 and parts[1] == uploads.FOLDER:
        art = "Import"  # ganzer Ordner oder ZIP (z. B. ecoreps-Takeout): behält seine eigene Gliederung
    elif PurePosixPath(name).suffix.lower() in (".url", ".webloc") or ORGA.search(stem):
        art = "Organisatorisches"  # Dateiname vor Ordner: „Deckblatt“ im Klausurordner ist keine Klausur
    elif FOLDER_ORGA.search(folders):
        art = "Organisatorisches"
    elif KLAUSUR.search(stem) or KLAUSUR.search(folders):
        art = "Altklausur"
    elif FORMEL.search(stem):
        art = "Formelsammlung"
    elif UEBUNG.search(stem) or UEBUNG.search(folders):
        art = "Übung"
    elif VORLESUNG.search(stem) or VORLESUNG.search(folders):
        art = "Vorlesung"
    elif len(parts) == 3 and parts[1] == uploads.FOLDER:
        art = "Nicht einsortiert"  # lose eigene Datei ohne erkennbare Art: wartet auf „Einsortieren“
    else:
        art = "Sonstiges"

    nr = number_of(stem) if art in ("Vorlesung", "Übung") else None
    jahr = termin = None
    if art == "Altklausur":
        year, term = YEAR.search(stem) or YEAR.search(folders), TERM.search(stem)
        jahr = int(year.group(1)) if year else None
        termin = int(term.group(1)) if term else None
    return {"art": art, "nr": nr, "jahr": jahr, "termin": termin, "loesung": loesung}


def natural(name: str) -> tuple:
    """Name zum Vergleichen: Zahlen als Zahlen (E2 vor E10); Leerzeichen, „_“ und „-“ zählen gleich.
    Die Endung zählt zuletzt, damit „Blatt.pdf“ vor „Blatt_Anhang.pdf“ bleibt."""
    path = PurePosixPath(name.casefold())
    parts = re.split(r"(\d+)", re.sub(r"[ _\-]+", " ", path.stem))
    return [int(p) if i % 2 else p for i, p in enumerate(parts)], path.suffix


def sort_key(info: dict, name: str, mtime: float = 0) -> tuple:
    """Reihenfolge innerhalb einer Art: Vorlesungen und Übungen nach Nummer (Lösung direkt hinter dem Blatt),
    ohne Nummer dahinter nach Datum aus ILIAS (Tag), dann Name. Altklausuren neueste zuerst (Termin 1 vor 2,
    Aufgabe vor Lösung), sonst nach Name."""
    if info["art"] == "Altklausur":
        return (-(info["jahr"] or 0), info["termin"] or 0, info["loesung"], natural(name))
    if info["art"] in ("Vorlesung", "Übung"):
        day = int(mtime // 86400) if info["nr"] is None else 0
        return (info["nr"] is None, info["nr"] or 0, info["loesung"], day, natural(name))
    return (0, 0, info["loesung"], natural(name))
